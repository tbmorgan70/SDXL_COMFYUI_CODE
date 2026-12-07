"""
Dataset Window — the review grid of the Dataset Builder (Sorter 3.10).

Pages of thumbnails with a tick box, coloured warning badges and megapixels;
a side panel with a larger preview, the raw model output, the final caption
(editable), Crop… and Reject. Caption kept images runs the captioner on a
worker thread; results are cached in the image index by pixel hash, so a
re-run is served from there without loading a model. Write dataset copies
the ticked images with their captions on a worker thread.

Tk images are only made on the main thread: workers hand PIL images and
results over queues to an after() poller (same pattern as DuplicatesWindow).
"""

import copy
import io
import os
import queue
import subprocess
import threading
import tkinter as tk
from collections import OrderedDict
from pathlib import Path
from tkinter import messagebox
from typing import Callable, Dict, List, Optional, Tuple

import customtkinter as ctk
from PIL import Image

from core.image_index import ImageIndex, pixel_sha256
from core.prompt_scrubber import PromptScrubber, ensure_user_rules, parse_rules
from crop_editor import CropEditor
from sorters.crop_tool import DEFAULT_CROP_PRESET, CropRect
from sorters.dataset_builder import (MANIFEST_NAME, Composed, DatasetItem, DatasetSettings,
                                     WriteResult, badges, compose_caption, ensure_style_rules,
                                     output_conflicts, prepare_image, write_dataset)

SORTER_DIR = Path(__file__).resolve().parent
SENTENCE_TASK = "<MORE_DETAILED_CAPTION>"
WD_TAGGER = "wd"                # DatasetSettings.tagger value for the WD tagger
THUMB_SIZE = 150
PREVIEW_SIZE = 380
COLUMNS = 5
POLL_MS = 40
THUMB_CACHE = 160               # CTkImages kept (a few pages' worth)

RED, ORANGE, GREY = "#C62828", "#E67E22", "#616161"
SELECT_COLOR = "#1E88E5"
BADGE_COLORS = {"error": RED, "flagged": RED, "near-duplicate": ORANGE, "small": ORANGE,
                "watermark": ORANGE, "stale": ORANGE, "similar": GREY, "generated": GREY}
BADGE_SHORT = {"error": "error", "flagged": "flag", "near-duplicate": "near", "similar": "similar",
               "small": "small", "watermark": "text", "stale": "stale", "generated": "meta"}


def default_factory(settings: DatasetSettings) -> Tuple[object, Optional[object]]:
    """(sentence model, tag model or None). Loads weights: call on a worker thread."""
    from core.captioner import WD_DIR, PromptGen, WDTagger
    sentence = PromptGen(settings.promptgen_dir)
    if settings.tagger != WD_TAGGER:
        return sentence, None
    try:
        return sentence, WDTagger(WD_DIR, settings.wd_threshold)
    except Exception:
        sentence.close()
        raise


def model_names(settings: DatasetSettings) -> Tuple[str, str]:
    """(sentence, tags) cache keys — the names the default factory's models carry,
    known without loading them. WD tags are keyed per threshold."""
    from core.captioner import PromptGen, wd_cache_name
    return PromptGen.name, (wd_cache_name(settings.wd_threshold) if settings.tagger == WD_TAGGER
                            else PromptGen.name)


def _listing(lines: List[str], limit: int = 20) -> str:
    more = [f"…and {len(lines) - limit} more"] if len(lines) > limit else []
    return "\n".join("  " + line for line in lines[:limit] + more)


def _empty_scrubber() -> PromptScrubber:
    return PromptScrubber(*parse_rules(""))


def _mtime(path: Optional[Path]) -> Optional[float]:
    try:
        return path.stat().st_mtime if path else None
    except OSError:
        return None


class DatasetWindow(ctk.CTkToplevel):
    PAGE_SIZE = 40

    def __init__(self, parent, index: ImageIndex, items: List[DatasetItem],
                 settings: DatasetSettings, log_fn: Callable[[str], None],
                 captioner_factory: Callable[[DatasetSettings], Tuple[object, Optional[object]]]
                 = default_factory,
                 sorter_dir: Path = SORTER_DIR):
        super().__init__(parent)
        self.index = index
        self.items = items
        self.settings = settings
        self.log_fn = log_fn
        self.captioner_factory = captioner_factory
        self.page = 0
        self.selected: Optional[int] = None
        self.last_write: Optional[WriteResult] = None
        self._captioning = self._writing = self._loading = False
        self._stop = threading.Event()
        self._pending: set = set()          # indices to caption once the current job ends
        self._run_total = self._run_done = self._run_failed = 0
        self._load_failed = False
        self._closed = False
        self._editor: Optional[CropEditor] = None
        self._crop_index: Optional[int] = None

        self.dataset_dir = Path(settings.output_root) / settings.name
        self.dataset_dir.mkdir(parents=True, exist_ok=True)
        self.style_path = ensure_style_rules(self.dataset_dir, sorter_dir)
        self.scrub_path = ensure_user_rules(sorter_dir)
        self._rules_mtimes = None
        self._style = self._scrub = _empty_scrubber()
        self._load_rules()

        self._thumbs: "OrderedDict[tuple, ctk.CTkImage]" = OrderedDict()
        self._waiting: Dict[tuple, List[ctk.CTkLabel]] = {}
        self._requested: set = set()
        self._cells: Dict[int, dict] = {}
        self._loader_q: "queue.Queue" = queue.Queue()
        self._thumb_q: "queue.Queue" = queue.Queue()
        self._events: "queue.Queue" = queue.Queue()

        self.title(f"📚 Dataset — {settings.name}")
        self.geometry("1500x950")
        self._build_ui()
        self.bind("<KeyPress>", self.on_key)
        self.bind("<FocusIn>", lambda e: self.reload_rules())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._thumb_worker, daemon=True).start()
        self._poll_job = self.after(POLL_MS, self._poll)
        self._render_page()
        if items:
            self.select(0)
        self._load_cached()

    # ------------------------------------------------------------------ layout

    def _build_ui(self):
        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=10, pady=(10, 5))
        ctk.CTkLabel(top, text=self.settings.name, font=ctk.CTkFont(size=15, weight="bold")
                     ).pack(side="left", padx=10, pady=8)
        self.counts_label = ctk.CTkLabel(top, text="")
        self.counts_label.pack(side="left", padx=10)
        self.caption_btn = ctk.CTkButton(top, text="Caption kept images", command=self.caption_all)
        self.stop_btn = ctk.CTkButton(top, text="Stop", width=60, fg_color="#555",
                                      command=self.stop, state="disabled")
        self.rules_btn = ctk.CTkButton(top, text="Edit style rules", fg_color="#555",
                                       command=self.edit_style_rules)
        self.write_btn = ctk.CTkButton(top, text="Write dataset", fg_color="#2E7D32",
                                       hover_color="#1B5E20", command=self.write)
        self.open_btn = ctk.CTkButton(top, text="Open folder", width=100, fg_color="#555",
                                      command=lambda: os.startfile(self.dataset_dir))
        for b in (self.caption_btn, self.stop_btn, self.rules_btn, self.write_btn, self.open_btn):
            b.pack(side="left", padx=4)
        self.progress = ctk.CTkProgressBar(top, width=140)
        self.progress.set(0)
        self.progress.pack(side="left", padx=8)
        self.status_label = ctk.CTkLabel(top, text="", text_color="#aaa", anchor="w")
        self.status_label.pack(side="left", padx=8, fill="x", expand=True)

        bar = ctk.CTkFrame(self)
        bar.pack(fill="x", padx=10, pady=5)
        self.prev_btn = ctk.CTkButton(bar, text="◀", width=40, command=lambda: self.change_page(-1))
        self.page_label = ctk.CTkLabel(bar, text="")
        self.next_btn = ctk.CTkButton(bar, text="▶", width=40, command=lambda: self.change_page(1))
        self.prev_btn.pack(side="left", padx=4)
        self.page_label.pack(side="left", padx=8)
        self.next_btn.pack(side="left", padx=4)
        ctk.CTkLabel(bar, text="←/→ move · Space tick · C crop", text_color="#888"
                     ).pack(side="right", padx=8)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.grid_frame = ctk.CTkScrollableFrame(body)
        self.grid_frame.pack(side="left", fill="both", expand=True)
        self.side = ctk.CTkFrame(body, width=560)
        self.side.pack(side="right", fill="y", padx=(10, 0))
        self.side.pack_propagate(False)
        self._build_side(self.side)

    def _build_side(self, side):
        self.preview_area = ctk.CTkFrame(side, height=PREVIEW_SIZE + 10, fg_color="transparent")
        self.preview_area.pack(fill="x", padx=8, pady=(8, 4))
        self.preview_area.pack_propagate(False)
        self.preview = ctk.CTkLabel(self.preview_area, text="")
        self.preview.pack(fill="both", expand=True)
        self.info_label = ctk.CTkLabel(side, text="", anchor="w")
        self.info_label.pack(fill="x", padx=8)
        self.badge_label = ctk.CTkLabel(side, text="", anchor="w", justify="left", wraplength=530)
        self.badge_label.pack(fill="x", padx=8)
        small = ctk.CTkFont(size=11)
        ctk.CTkLabel(side, text="Tags (model)", anchor="w", font=small).pack(fill="x", padx=8)
        self.tags_box = ctk.CTkTextbox(side, height=50, wrap="word", state="disabled")
        self.tags_box.pack(fill="x", padx=8)
        ctk.CTkLabel(side, text="Sentence (model)", anchor="w", font=small).pack(fill="x", padx=8)
        self.sentence_box = ctk.CTkTextbox(side, height=60, wrap="word", state="disabled")
        self.sentence_box.pack(fill="x", padx=8)
        ctk.CTkLabel(side, text="Final caption", anchor="w", font=small).pack(fill="x", padx=8)
        self.caption_box = ctk.CTkTextbox(side, height=90, wrap="word")
        self.caption_box.pack(fill="x", padx=8)
        self.caption_box.bind("<KeyRelease>", self._on_caption_typed)
        links = ctk.CTkFrame(side, fg_color="transparent")
        links.pack(fill="x", padx=8)
        self.reset_link = ctk.CTkLabel(links, text="reset to generated", text_color="#64B5F6",
                                       cursor="hand2", font=ctk.CTkFont(size=11, underline=True))
        self.reset_link.pack(side="left")
        self.reset_link.bind("<Button-1>", lambda e: self._reset_selected())
        self.stale_label = ctk.CTkLabel(links, text="", text_color=ORANGE, font=small)
        self.stale_label.pack(side="left", padx=8)
        buttons = ctk.CTkFrame(side, fg_color="transparent")
        buttons.pack(fill="x", padx=8, pady=8)
        self.crop_btn = ctk.CTkButton(buttons, text="Crop…", width=100, command=self.start_crop)
        self.crop_btn.pack(side="left", padx=(0, 6))
        self.reject_btn = ctk.CTkButton(buttons, text="Reject", width=100, fg_color="#B71C1C",
                                        hover_color="#7F0000", command=self._reject_selected)
        self.reject_btn.pack(side="left")

    # ------------------------------------------------------------------ public API

    @property
    def busy(self) -> bool:
        return self._captioning or self._writing or self._loading

    def composed(self, item: DatasetItem) -> Composed:
        return compose_caption([t for t, _ in item.tags or []], item.sentence or "",
                               self.settings.caption_format, self.settings.trigger,
                               self._style, self._scrub, item.edited)

    def page_indices(self) -> List[int]:
        start = self.page * self.PAGE_SIZE
        return list(range(start, min(start + self.PAGE_SIZE, len(self.items))))

    def change_page(self, delta: int) -> None:
        last = max(0, (len(self.items) - 1) // self.PAGE_SIZE)
        page = min(max(self.page + delta, 0), last)
        if page != self.page:
            self.page = page
            self._render_page()

    def select(self, i: int) -> None:
        if not self.items or self._editor is not None:
            return
        i = min(max(i, 0), len(self.items) - 1)
        old, self.selected = self.selected, i
        if i // self.PAGE_SIZE != self.page:
            self.page = i // self.PAGE_SIZE
            self._render_page()
        else:
            for n in (old, i):
                if n in self._cells:
                    self._cells[n]["frame"].configure(border_color=self._border(n))
        self._show_side()

    def toggle(self, i: int) -> None:
        self.items[i].ticked = not self.items[i].ticked
        self._update_item(i)

    def set_edit(self, i: int, text: Optional[str]) -> None:
        item = self.items[i]
        item.edited = text
        item.stale = False          # typed after the crop, or reset: either way reviewed
        self._update_item(i, caption_box=False)

    def apply_crop(self, i: int, rect: CropRect, preset: str) -> None:
        item = self.items[i]
        try:
            crop_pixel = pixel_sha256(prepare_image(Path(item.source), rect))
        except Exception as e:
            self._status(f"Can't crop {Path(item.source).name}: {e}")
            return
        item.crop, item.crop_preset, item.crop_pixel = rect, preset, crop_pixel
        item.tags = item.sentence = item.error = None
        item.stale = item.edited is not None
        self._update_item(i)
        self._caption([i])

    def caption_all(self) -> None:
        if self.busy:
            return
        todo = [i for i, it in enumerate(self.items) if it.ticked and it.pixel]
        if not todo:
            self._status("Nothing ticked to caption")
            return
        self._caption(todo)

    def stop(self) -> None:
        if self._loading:
            self._stop.set()                # closing while saved captions are still being read
        if self._captioning:
            self._stop.set()
            self._pending.clear()
            self._status("Stopping after this image…")

    def write(self) -> None:
        """Start writing the ticked images. Refused (with a message) while any ticked caption
        is flagged; the result lands in last_write and the log when the worker finishes."""
        if self.busy:
            self._status("Wait for the current job to finish")
            return None
        captions = {it.source: self.composed(it) for it in self.items}
        flagged = [it for it in self.items if it.ticked and captions[it.source].flags]
        if flagged:
            self._warn_flagged(flagged, captions)
            return None
        if not any(it.ticked for it in self.items):
            self._status("Nothing ticked to write")
            return None
        bare = [it for it in self.items if it.ticked and it.tags is None
                and it.sentence is None and it.edited is None]
        if bare:
            failed = sum(1 for it in bare if (it.error or "").startswith("caption failed"))
            if not messagebox.askyesno(
                    "Write dataset",
                    f"{len(bare)} ticked images have no caption ({failed} failed). Write them with "
                    f"only the trigger word?\n\n{_listing([Path(it.source).name for it in bare])}\n\n"
                    "Choose No, then run Caption kept images (or untick them).",
                    default=messagebox.NO, parent=self):
                return None
        conflicts = output_conflicts(self.items, self.settings)
        if conflicts:
            self._status("Your own files are in the way — nothing written")
            messagebox.showwarning(
                "Write dataset",
                f"The dataset folder already has numbered files this dataset didn't write. "
                f"Move or rename them, then write again (nothing was written):\n\n"
                f"{_listing([p.name for p in conflicts])}", parent=self)
            return None
        if (self.dataset_dir / MANIFEST_NAME).is_file() and not messagebox.askyesno(
                "Write dataset", "Replace the files this dataset wrote before? "
                "Your own files in the folder are kept.", parent=self):
            return None
        snapshot = [copy.copy(it) for it in self.items]     # edits during the write wait
        self._writing = True
        self._set_buttons()
        self._status("Writing…")
        self.progress.set(0)

        def run():
            try:
                result = write_dataset(snapshot, self.settings, captions,
                                       progress=lambda d, t, _s: self._events.put(("wprogress", d, t)))
            except Exception as e:
                self._events.put(("wfailed", str(e) or type(e).__name__))
            else:
                self._events.put(("written", result))

        threading.Thread(target=run, daemon=True).start()
        return None

    def reload_rules(self) -> None:
        """Re-read style_rules.txt / scrub_rules.txt if either changed on disk."""
        if self._load_rules():
            self._render_page()
            self._show_side()

    def edit_style_rules(self) -> None:
        subprocess.Popen(["notepad", str(self.style_path)])

    def on_key(self, event) -> Optional[str]:
        k = event.keysym
        if self._editor is not None:
            if k == "Escape":
                self.end_crop()
            else:
                self._editor.handle_key(event)
            return "break"
        if isinstance(getattr(event, "widget", None), (tk.Text, tk.Entry)):
            return None             # typing in the caption box
        if self.selected is None:
            return None
        if k in ("Right", "Left"):
            self.select(self.selected + (1 if k == "Right" else -1))
        elif k == "space":
            self.toggle(self.selected)
        elif k in ("c", "C"):
            self.start_crop()
        else:
            return None
        return "break"

    # ------------------------------------------------------------------ crop mode

    def start_crop(self) -> None:
        i = self.selected
        if i is None or self._editor is not None or not self.items[i].pixel:
            return
        item = self.items[i]
        self._crop_index = i
        self.preview.pack_forget()
        self.preview_area.configure(height=PREVIEW_SIZE + 140)
        self._editor = CropEditor(self.preview_area, preset_label=item.crop_preset or DEFAULT_CROP_PRESET,
                                  ai_enabled=False, model_path=None,
                                  on_confirm=self._on_crop_confirm, log=self.log_fn)
        self._editor.pack(fill="both", expand=True)
        self._editor.load(Path(item.source))
        self.crop_btn.configure(text="Cancel crop", command=self.end_crop)
        self._status("Crop: drag to move, wheel to zoom, Tab size · Enter confirms, Esc cancels")

    def _on_crop_confirm(self, path, rect: CropRect, preset: str) -> None:
        i = self._crop_index
        self.after_idle(self.end_crop)      # not inside the editor's own key handler
        if i is not None:
            self.apply_crop(i, rect, preset)

    def end_crop(self) -> None:
        editor, self._editor, self._crop_index = self._editor, None, None
        if editor is None:
            return
        editor.shutdown()
        editor.destroy()
        self.preview_area.configure(height=PREVIEW_SIZE + 10)
        self.preview.pack(fill="both", expand=True)
        self.crop_btn.configure(text="Crop…", command=self.start_crop)
        self._status("")
        self._show_side()
        self.focus_set()

    # ------------------------------------------------------------------ captioning

    def _load_cached(self) -> None:
        """Fill items from the index cache (no model) on a worker, so a re-opened dataset shows
        and writes its captions without running Caption kept images again."""
        jobs = [(i, it.cache_pixel) for i, it in enumerate(self.items)
                if it.pixel and (it.tags is None or it.sentence is None)]
        if not jobs:
            return
        self._loading = True
        self._set_buttons()
        self._status("Reading saved captions…")
        threading.Thread(target=self._cache_worker, args=(jobs, self._stop, model_names(self.settings)),
                         daemon=True).start()

    def _cache_worker(self, jobs, stop: threading.Event, names: Tuple[str, str]) -> None:
        sentence_name, tag_name = names
        try:
            for i, pixel in jobs:
                if stop.is_set():
                    break
                tags = self.index.get_tags(pixel, tag_name)
                sentence = self.index.get_caption(pixel, sentence_name, SENTENCE_TASK)
                if tags is not None or sentence is not None:
                    self._events.put(("cached", i, pixel, tags, sentence))
        finally:
            self._events.put(("cache_done",))

    def _caption(self, indices: List[int]) -> None:
        if self.busy:
            self._pending.update(indices)
            return
        jobs = [(i, it.source, it.crop, it.cache_pixel) for i, it in
                ((i, self.items[i]) for i in sorted(set(indices)))]
        self._captioning, self._load_failed = True, False
        self._stop.clear()
        self._run_total, self._run_done, self._run_failed = len(jobs), 0, 0
        self._set_buttons()
        self.progress.set(0)
        self._status(f"Captioning 0 / {len(jobs)}…")
        threading.Thread(target=self._caption_worker,
                         args=(jobs, self._stop, model_names(self.settings)), daemon=True).start()

    def _caption_worker(self, jobs, stop: threading.Event, names: Tuple[str, str]) -> None:
        sentence_name, tag_name = names
        sentence_model = tag_model = None
        try:
            for i, source, crop, pixel in jobs:
                if stop.is_set():
                    break
                tags = self.index.get_tags(pixel, tag_name)
                sentence = self.index.get_caption(pixel, sentence_name, SENTENCE_TASK)
                if tags is not None and sentence is not None:
                    self._events.put(("item", i, pixel, tags, sentence))
                    continue
                if sentence_model is None:
                    try:
                        sentence_model, tag_model = self.captioner_factory(self.settings)
                    except Exception as e:
                        self._events.put(("load_failed", str(e) or type(e).__name__))
                        return
                    sentence_name = sentence_model.name
                    tag_name = (tag_model or sentence_model).name
                try:
                    img = prepare_image(Path(source), crop)
                    if tags is None:
                        tags = list((tag_model or sentence_model).tags(img))
                        self.index.put_tags(pixel, tag_name, tags)
                    if sentence is None:
                        sentence = sentence_model.sentence(img)
                        self.index.put_caption(pixel, sentence_name, SENTENCE_TASK, sentence)
                    self._events.put(("item", i, pixel, tags, sentence))
                except Exception as e:
                    self._events.put(("error", i, pixel, str(e) or type(e).__name__))
        finally:
            for model in {id(m): m for m in (tag_model, sentence_model) if m is not None}.values():
                try:
                    model.close()
                except Exception:
                    pass
            self._events.put(("caption_done", stop.is_set()))

    def _model_folders(self) -> str:
        folders = [self.settings.promptgen_dir]
        if self.settings.tagger == WD_TAGGER:
            from core.captioner import WD_DIR
            folders.append(str(WD_DIR))
        return "\n".join(folders)

    def _handle_event(self, ev) -> None:
        kind = ev[0]
        if kind == "cached":
            i, pixel, tags, sentence = ev[1:]
            item = self.items[i]
            if item.cache_pixel == pixel:
                if item.tags is None and tags is not None:
                    item.tags = tags
                if item.sentence is None and sentence is not None:
                    item.sentence = sentence
                self._update_item(i)
        elif kind == "cache_done":
            self._loading = False
            self._status("")
            self._after_job()
        elif kind in ("item", "error"):
            i, pixel = ev[1], ev[2]
            self._run_done += 1
            self.progress.set(self._run_done / max(1, self._run_total))
            self._status(f"Captioning {self._run_done} / {self._run_total}…")
            item = self.items[i]
            if item.cache_pixel != pixel:
                return              # re-cropped meanwhile; its own run is queued
            if kind == "item":
                item.tags, item.sentence, item.error = ev[3], ev[4], None
            else:
                self._run_failed += 1
                item.error = f"caption failed: {ev[3]}"
                self.log_fn(f"  ⚠ Caption failed for {Path(item.source).name}: {ev[3]}")
            self._update_item(i)
        elif kind == "load_failed":
            self._load_failed = True
            self._pending.clear()
            msg = (f"Couldn't load the captioning model:\n{ev[1]}\n\n"
                   f"Model folder:\n{self._model_folders()}")
            self.log_fn("⚠ " + msg.replace("\n", " "))
            messagebox.showerror("Captioning", msg, parent=self)
        elif kind == "caption_done":
            self._captioning = False
            if self._load_failed:
                self._status("Model didn't load — nothing captioned")
            else:
                ok = self._run_done - self._run_failed
                text = f"{'Stopped: ' if ev[1] else ''}captioned {ok} of {self._run_total}"
                if self._run_failed:
                    text += f", {self._run_failed} failed"
                self._status(text)
                self.log_fn(f"📚 Dataset {self.settings.name}: {text}")
            self._after_job()
        elif kind == "wprogress":
            self.progress.set(ev[1] / max(1, ev[2]))
            self._status(f"Writing {ev[1]} / {ev[2]}…")
        elif kind in ("written", "wfailed"):
            self._writing = False
            if kind == "written":
                self._finish_write(ev[1])
            else:
                self._status(f"Write failed: {ev[1]}")
                self.log_fn(f"⚠ Dataset write failed: {ev[1]}")
                messagebox.showerror("Write dataset", f"Write failed:\n{ev[1]}", parent=self)
            self._after_job()

    def _after_job(self) -> None:
        self._set_buttons()
        if self._pending and not self._closed:
            todo, self._pending = sorted(self._pending), set()
            self._caption(todo)

    # ------------------------------------------------------------------ writing

    def _finish_write(self, result: WriteResult) -> None:
        self.last_write = result
        self.progress.set(1)
        self.log_fn(f"📚 Wrote {result.written} images to {result.out_dir}")
        for source, reason in result.skipped:
            self.log_fn(f"  ⚠ Skipped {Path(source).name}: {reason}")
        text = f"Wrote {result.written}"
        if result.skipped:
            text += f", skipped {len(result.skipped)}"
            lines = [f"{Path(s).name}: {r}" for s, r in result.skipped]
            messagebox.showwarning("Write dataset", f"{len(result.skipped)} images couldn't be "
                                   f"written:\n\n{_listing(lines)}", parent=self)
        self._status(text)

    def _warn_flagged(self, flagged: List[DatasetItem], captions: Dict[str, Composed]) -> None:
        lines = [f"{Path(it.source).name}: {', '.join(captions[it.source].flags)}" for it in flagged]
        self._status(f"{len(flagged)} flagged captions block writing")
        messagebox.showwarning(
            "Flagged words",
            f"{len(flagged)} ticked captions contain flagged words. Edit them clean or "
            f"untick the images, then write again:\n\n{_listing(lines)}", parent=self)

    # ------------------------------------------------------------------ rendering

    def _load_rules(self) -> bool:
        mtimes = (_mtime(self.style_path), _mtime(self.scrub_path))
        if mtimes == self._rules_mtimes:
            return False
        self._rules_mtimes = mtimes
        loaded = []
        for path in (self.style_path, self.scrub_path):
            try:
                loaded.append(PromptScrubber.from_file(path) if path else _empty_scrubber())
            except OSError as e:
                self.log_fn(f"⚠ Can't read {path}: {e}")
                loaded.append(_empty_scrubber())
        self._style, self._scrub = loaded
        return True

    def _status(self, text: str) -> None:
        self.status_label.configure(text=text)

    def _set_buttons(self) -> None:
        idle = "disabled" if self.busy else "normal"
        self.caption_btn.configure(state=idle)
        self.write_btn.configure(state=idle)
        self.stop_btn.configure(state="normal" if self._captioning else "disabled")

    def _border(self, i: int) -> str:
        return SELECT_COLOR if i == self.selected else "#2b2b2b"

    def _render_page(self) -> None:
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self._waiting.clear()
        self._cells = {}
        pages = max(1, (len(self.items) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page_label.configure(text=f"Page {self.page + 1} / {pages}")
        self.prev_btn.configure(state="normal" if self.page > 0 else "disabled")
        self.next_btn.configure(state="normal" if self.page < pages - 1 else "disabled")
        for n, i in enumerate(self.page_indices()):
            self._make_cell(n, i)
        self._update_counts()

    def _make_cell(self, n: int, i: int) -> None:
        cell = ctk.CTkFrame(self.grid_frame, corner_radius=6, border_width=2,
                            border_color=self._border(i))
        cell.grid(row=n // COLUMNS, column=n % COLUMNS, padx=4, pady=4, sticky="n")
        thumb = ctk.CTkLabel(cell, text="…", width=THUMB_SIZE, height=THUMB_SIZE)
        thumb.pack(padx=4, pady=(4, 0))
        thumb.bind("<Button-1>", lambda e, i=i: self._on_thumb_click(i))
        strip = ctk.CTkFrame(cell, fg_color="transparent", height=18)
        strip.pack(fill="x", padx=4)
        row = ctk.CTkFrame(cell, fg_color="transparent")
        row.pack(fill="x", padx=4, pady=(0, 4))
        var = ctk.BooleanVar(value=self.items[i].ticked)
        ctk.CTkCheckBox(row, text="", width=22, variable=var,
                        command=lambda i=i: self.toggle(i)).pack(side="left")
        mp = ctk.CTkLabel(row, text="", font=ctk.CTkFont(size=10))
        mp.pack(side="right")
        self._cells[i] = {"frame": cell, "thumb": thumb, "strip": strip, "var": var, "mp": mp,
                          "key": None}
        self._fill_cell(i)

    def _on_thumb_click(self, i: int) -> None:
        self.select(i)
        self.focus_set()        # out of the caption box, so ←/→/Space/C work again

    def _fill_cell(self, i: int) -> None:
        cell, item = self._cells[i], self.items[i]
        cell["var"].set(item.ticked)
        for w in cell["strip"].winfo_children():
            w.destroy()
        for b in badges(item, self.composed(item)):
            ctk.CTkLabel(cell["strip"], text=BADGE_SHORT[b], fg_color=BADGE_COLORS[b],
                         text_color="white", corner_radius=4, height=16,
                         font=ctk.CTkFont(size=9)).pack(side="left", padx=1)
        cell["mp"].configure(text=f"{'✂ ' if item.crop else ''}{item.megapixels:.2f} MP")
        key = self._thumb_key(item, THUMB_SIZE)
        if key != cell["key"]:
            cell["key"] = key
            self._show_image(cell["thumb"], key, item)

    def _update_item(self, i: int, caption_box: bool = True) -> None:
        if i in self._cells:
            self._fill_cell(i)
        if i == self.selected:
            self._show_side(caption_box)
        self._update_counts()

    def _update_counts(self) -> None:
        kept = sum(1 for it in self.items if it.ticked)
        self.counts_label.configure(text=f"{kept} kept / {len(self.items)} images")

    def _show_side(self, caption_box: bool = True) -> None:
        i = self.selected
        if i is None:
            return
        item = self.items[i]
        composed = self.composed(item)
        info = f"#{i + 1}  {Path(item.source).name} · {item.width}×{item.height} · {item.megapixels:.2f} MP"
        if item.crop:
            info += f" · cropped ({item.crop_preset})"
        self.info_label.configure(text=info)
        words = badges(item, composed)
        detail = []
        if item.dup_of:
            detail.append(f"{item.dup_kind} of {Path(item.dup_of).name}")
        if composed.flags:
            detail.append("flagged words: " + ", ".join(composed.flags))
        if item.error:
            detail.append(item.error)
        self.badge_label.configure(text=" · ".join(words) + ("\n" + "\n".join(detail) if detail else ""))
        tags = ", ".join(t for t, _ in item.tags) if item.tags is not None else "(not captioned yet)"
        for box, text in ((self.tags_box, tags), (self.sentence_box, item.sentence or "")):
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", text)
            box.configure(state="disabled")
        if caption_box:
            self.caption_box.delete("1.0", "end")
            self.caption_box.insert("1.0", composed.text)
        self.stale_label.configure(
            text="Edited before the crop — may be stale; reset to regenerate" if item.stale else "")
        self.reject_btn.configure(text="Reject" if item.ticked else "Keep")
        if self._editor is None:
            self._show_image(self.preview, self._thumb_key(item, PREVIEW_SIZE), item)

    def _on_caption_typed(self, _event) -> None:
        i = self.selected
        if i is None:
            return
        text = self.caption_box.get("1.0", "end-1c")
        item = self.items[i]
        if text == self.composed(item).text:
            return
        self.set_edit(i, text)

    def _reset_selected(self) -> None:
        if self.selected is not None:
            self.set_edit(self.selected, None)
            self._show_side()

    def _reject_selected(self) -> None:
        if self.selected is not None:
            self.toggle(self.selected)

    # ------------------------------------------------------------------ thumbnails

    @staticmethod
    def _thumb_key(item: DatasetItem, size: int) -> tuple:
        crop = (item.crop.x, item.crop.y, item.crop.w, item.crop.h) if item.crop else None
        return (item.source, crop, size)

    def _show_image(self, label: ctk.CTkLabel, key: tuple, item: DatasetItem) -> None:
        label.wanted_key = key          # a late arrival for an older key is ignored
        img = self._thumbs.get(key)
        if img is not None:
            self._thumbs.move_to_end(key)
            label.configure(image=img, text="")
            return
        label.configure(image=None, text="…" if item.pixel else "unreadable")
        if not item.pixel:
            return
        self._waiting.setdefault(key, []).append(label)
        if key not in self._requested:
            self._requested.add(key)
            self._loader_q.put((key, item.crop))

    def _thumb_worker(self) -> None:
        while True:
            job = self._loader_q.get()
            if job is None:
                return
            (source, _crop_key, size), crop = job
            try:
                blob = self.index.thumbnail(source) if crop is None and size == THUMB_SIZE else None
                pil = (Image.open(io.BytesIO(blob)).convert("RGB") if blob
                       else prepare_image(Path(source), crop))
                pil.thumbnail((size, size))
            except Exception:
                pil = None
            self._thumb_q.put((job[0], pil))

    def _poll(self) -> None:
        try:
            while True:
                try:
                    key, pil = self._thumb_q.get_nowait()
                except queue.Empty:
                    break
                self._requested.discard(key)
                labels = self._waiting.pop(key, [])
                if pil is None:
                    continue
                img = ctk.CTkImage(light_image=pil, size=pil.size)
                self._thumbs[key] = img
                while len(self._thumbs) > THUMB_CACHE:
                    self._thumbs.popitem(last=False)
                for label in labels:
                    if label.winfo_exists() and getattr(label, "wanted_key", None) == key:
                        label.configure(image=img, text="")
            while True:
                try:
                    self._handle_event(self._events.get_nowait())
                except queue.Empty:
                    break
        finally:
            if not self._closed:
                self._poll_job = self.after(POLL_MS, self._poll)

    # ------------------------------------------------------------------ closing

    def _on_close(self) -> None:
        if self.busy:
            self.stop()
            self._status("Finishing…")
            self.after(200, self._on_close)
            return
        self.destroy()

    def destroy(self):
        self._closed = True
        self._stop.set()
        self._loader_q.put(None)
        try:
            self.after_cancel(self._poll_job)
        except Exception:
            pass
        if self._editor is not None:
            self._editor.shutdown()
        super().destroy()
