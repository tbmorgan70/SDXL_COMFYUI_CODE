"""
Tag Preview Window — see where every image would go before anything is touched.

Folders with counts on the left, thumbnails of the selected one on the right.
Moving Certainty re-files everything in memory; no model runs. Unticked folders
are left out. Copying or moving runs on a worker thread.

Thumbnails come from the index (decoded on a worker thread; Tk images are only
made on the main thread).
"""

import io
import os
import queue
import threading
from pathlib import Path
from tkinter import messagebox
from typing import Callable, Dict, List, Optional, Set

import customtkinter as ctk
from PIL import Image

from core.image_index import ImageIndex, ImageRow
from sorters.tag_sorter import (CERTAINTY_DEFAULT, CERTAINTY_MAX, STORE_THRESHOLD, UNSURE, Assignment,
                                NotEnoughSpace, SortGroup, SortResult, Tags, assign, folder_counts,
                                write_sort)

THUMB_SIZE = 150
COLUMNS = 6
POLL_MS = 40
SLIDER_DELAY_MS = 150       # re-file this long after the slider moves, not on every pixel
TRIAGE_BUCKETS = 4


def _images(n: int) -> str:
    return f"{n:,} image" + ("" if n == 1 else "s")


class TagPreviewWindow(ctk.CTkToplevel):
    PAGE_SIZE = 40

    def __init__(self, parent, index: ImageIndex, rows: List[ImageRow], tags: Dict[str, Tags],
                 group: SortGroup, output: str, move: bool, log_fn: Callable[[str], None],
                 on_triage: Callable[[str, List[str]], None]):
        super().__init__(parent)
        self.index = index
        self.rows = rows
        self.tags = tags
        self.group = group
        self.output = output
        self.move = move
        self.log_fn = log_fn
        self.on_triage = on_triage

        self.certainty = CERTAINTY_DEFAULT
        self.assignments: List[Assignment] = []
        self.counts = []
        names = [name for name, _tags in group.folders]
        # When moving, uncertain files stay where they are unless asked for
        self.ticked: Dict[str, bool] = {**dict.fromkeys(names, True), UNSURE: not move}
        self.selected = ""
        self.page = 0
        self.result: Optional[SortResult] = None
        self.captions: List[str] = []
        self.thumb_labels: Dict[str, ctk.CTkLabel] = {}     # path -> label, current page only

        self._busy = False
        self._closed = False
        self._stop = threading.Event()
        self._slider_job = None
        self._sent: List[str] = []                          # folders of the last run, fullest first
        self._thumbs: Dict[str, ctk.CTkImage] = {}
        self._requested: Set[str] = set()
        self._loader_q: "queue.Queue" = queue.Queue()
        self._thumb_q: "queue.Queue" = queue.Queue()
        self._events: "queue.Queue" = queue.Queue()

        self.title(f"🏷️ Sort by Tag — {group.name}")
        self.geometry("1280x900")
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._thumb_worker, daemon=True).start()
        self._poll_job = self.after(POLL_MS, self._poll)
        self._refile()

    # ------------------------------------------------------------------ layout

    def _build_ui(self) -> None:
        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=10, pady=(10, 5))
        self.summary_label = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self.summary_label.pack(side="left", padx=10, pady=8)
        self.slider_row = ctk.CTkFrame(top, fg_color="transparent")
        ctk.CTkLabel(self.slider_row, text="Certainty:").pack(side="left")
        self.slider = ctk.CTkSlider(self.slider_row, from_=STORE_THRESHOLD, to=CERTAINTY_MAX, width=220,
                                    command=self.on_slider)
        self.slider.set(self.certainty)
        self.slider.pack(side="left", padx=8)
        self.certainty_label = ctk.CTkLabel(self.slider_row, text=f"{self.certainty:.0%}", width=40)
        self.certainty_label.pack(side="left")
        if self.group.needs_tags:
            self.slider_row.pack(side="right", padx=10)

        bar = ctk.CTkFrame(self)
        bar.pack(side="bottom", fill="x", padx=10, pady=(5, 10))
        self.prev_btn = ctk.CTkButton(bar, text="◀ Prev", width=80, command=lambda: self.change_page(-1))
        self.page_label = ctk.CTkLabel(bar, text="")
        self.next_btn = ctk.CTkButton(bar, text="Next ▶", width=80, command=lambda: self.change_page(1))
        self.prev_btn.pack(side="left", padx=4, pady=6)
        self.page_label.pack(side="left", padx=8)
        self.next_btn.pack(side="left", padx=4)
        self.start_btn = ctk.CTkButton(bar, text="", width=180, command=self.start)
        self.start_btn.pack(side="right", padx=8)
        self.stop_btn = ctk.CTkButton(bar, text="Stop", width=70, fg_color="#B71C1C",
                                      hover_color="#7F0000", state="disabled", command=self._stop.set)
        self.stop_btn.pack(side="right", padx=4)
        self.triage_btn = ctk.CTkButton(bar, text="🖼️ Open Unsure in Triage", command=self._open_triage)
        self.status_label = ctk.CTkLabel(bar, text="", text_color="#aaa")
        self.status_label.pack(side="right", padx=8)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=10, pady=5)
        self.folder_list = ctk.CTkScrollableFrame(body, width=240)
        self.folder_list.pack(side="left", fill="y", padx=(0, 8))
        self.grid_frame = ctk.CTkScrollableFrame(body)
        self.grid_frame.pack(side="left", fill="both", expand=True)

    # ------------------------------------------------------------------ public API

    def busy(self) -> bool:
        return self._busy

    def stop(self) -> None:
        """Stop after the current file."""
        self._stop.set()
        self._status("Finishing the current file…")

    def on_slider(self, value: float) -> None:
        self.certainty_label.configure(text=f"{value:.0%}")
        if self._slider_job is not None:
            self.after_cancel(self._slider_job)
        self._slider_job = self.after(SLIDER_DELAY_MS, lambda: self.set_certainty(value))

    def set_certainty(self, value: float) -> None:
        self._slider_job = None
        if self._busy:
            return
        self.certainty = round(value, 2)        # what the label says is what is used
        self.certainty_label.configure(text=f"{self.certainty:.0%}")
        self._refile()

    def toggle(self, folder: str) -> None:
        if not self._busy:
            self.ticked[folder] = not self.ticked[folder]
        self._render_folders()
        self._update_buttons()

    def select(self, folder: str) -> None:
        self.selected, self.page = folder, 0
        self._render_folders()
        self._render_page()

    def change_page(self, delta: int) -> None:
        self.page = max(0, min(self._pages() - 1, self.page + delta))
        self._render_page()

    def page_items(self) -> List[Assignment]:
        items = [a for a in self.assignments if a.folder == self.selected]
        return items[self.page * self.PAGE_SIZE:(self.page + 1) * self.PAGE_SIZE]

    def chosen(self) -> List[Assignment]:
        return [a for a in self.assignments if self.ticked[a.folder]]

    def start(self, confirm: bool = True) -> None:
        if self._slider_job is not None:        # the slider was just moved: use what it shows
            self.after_cancel(self._slider_job)
            self.set_certainty(self.slider.get())
        chosen = self.chosen()
        if self._busy or not chosen:
            return
        verb = "Move" if self.move else "Copy"
        if confirm and not messagebox.askyesno(
                "Sort by Tag", f"{verb} {_images(len(chosen))} into folders in:\n\n{self.output}", parent=self):
            return
        counts = [(n, name) for name, n in self.counts if self.ticked[name] and name != UNSURE]
        self._sent = [name for _n, name in sorted(counts, key=lambda c: -c[0])]
        self._busy = True
        self._stop.clear()
        self.triage_btn.pack_forget()
        self._update_buttons()
        self._status(f"0 / {len(chosen):,}")
        threading.Thread(target=self._write_worker, args=(chosen,), daemon=True).start()

    # ------------------------------------------------------------------ writing

    def _write_worker(self, chosen: List[Assignment]) -> None:
        try:
            result = write_sort(chosen, self.output, self.move,
                                progress=lambda d, t, _n: self._events.put(("progress", d, t)),
                                cancel=self._stop.is_set)
        except Exception as e:              # never leave the window stuck "busy"
            self._events.put(("failed", e))
        else:
            self._events.put(("done", result))

    def _finish(self, result: SortResult) -> None:
        self._busy = False
        self.result = result
        text = f"{'Moved' if self.move else 'Copied'} {_images(sum(result.done.values()))}"
        if result.already_there:
            text += f", {result.already_there:,} already there"
        if result.failed:
            text += f", {len(result.failed):,} failed (see the log)"
        if result.warnings:
            n = len(result.warnings)
            text += f", {n:,} .txt file{'' if n == 1 else 's'} not {'moved' if self.move else 'copied'} (see the log)"
        if result.cancelled or result.error:
            text = f"Stopped. {text}"
        self._status(text)
        self.log_fn(f"🏷️ Sort by Tag ({self.group.name}): {text} → {self.output}")
        for path, reason in result.failed + result.warnings:
            self.log_fn(f"  ⚠ {Path(path).name}: {reason}")
        if result.moved_paths:
            self.index.drop(result.moved_paths)
            gone = set(result.moved_paths)
            self.rows = [r for r in self.rows if r.path not in gone]
            self._refile()
        if result.done.get(UNSURE):
            self.triage_btn.pack(side="right", padx=8)
        self._update_buttons()
        if result.error:
            self.log_fn(f"⚠ Sort by Tag stopped early: {result.error}")
            messagebox.showerror("Sort by Tag", f"The sort stopped early:\n{result.error}\n\n{text}", parent=self)

    def _fail(self, error: Exception) -> None:
        self._busy = False
        self._update_buttons()
        if isinstance(error, NotEnoughSpace):
            message = (f"There isn't enough room in the output drive: this needs {error.needed / 1e9:.1f} GB "
                       f"and {error.free / 1e9:.1f} GB is free.\n\nNothing was copied.")
        else:
            message = f"Couldn't sort the images:\n{error}"
        self._status("Nothing sorted" if isinstance(error, NotEnoughSpace) else "Failed")
        self.log_fn("⚠ Sort by Tag: " + message.replace("\n", " "))
        messagebox.showerror("Sort by Tag", message, parent=self)

    def _open_triage(self) -> None:
        self.on_triage(os.path.join(self.output, UNSURE), self._sent[:TRIAGE_BUCKETS])

    # ------------------------------------------------------------------ rendering

    def _status(self, text: str) -> None:
        self.status_label.configure(text=text)

    def _pages(self) -> int:
        n = dict(self.counts).get(self.selected, 0)
        return max(1, -(-n // self.PAGE_SIZE))

    def _refile(self) -> None:
        self.assignments = assign(self.rows, self.tags, self.group, self.certainty)
        self.counts = folder_counts(self.assignments, self.group)
        names = [name for name, _n in self.counts]
        if self.selected not in names:
            self.selected, self.page = (names[0] if names else ""), 0
        self.page = min(self.page, self._pages() - 1)
        self.summary_label.configure(text=f"{self.group.name} · {_images(len(self.rows))}")
        self._render_folders()
        self._render_page()
        self._update_buttons()

    def _update_buttons(self) -> None:
        n = len(self.chosen())
        self.start_btn.configure(text=f"{'Move' if self.move else 'Copy'} {_images(n)}",
                                 state="normal" if n and not self._busy else "disabled")
        self.stop_btn.configure(state="normal" if self._busy else "disabled")
        self.slider.configure(state="disabled" if self._busy else "normal")

    def _render_folders(self) -> None:
        for child in self.folder_list.winfo_children():
            child.destroy()
        for name, n in self.counts:
            row = ctk.CTkFrame(self.folder_list, fg_color="transparent")
            row.pack(fill="x", pady=2)
            box = ctk.CTkCheckBox(row, text="", width=24, command=lambda f=name: self.toggle(f))
            if self.ticked[name]:
                box.select()
            box.pack(side="left")
            ctk.CTkButton(row, text=f"{name}  ({n:,})", anchor="w",
                          fg_color="#1f6aa5" if name == self.selected else "#3a3a3a",
                          command=lambda f=name: self.select(f)).pack(side="left", fill="x", expand=True)

    @staticmethod
    def _caption(a: Assignment) -> str:
        if a.score is None:
            return "no matching tag" if a.folder == UNSURE else f"{a.row.width}×{a.row.height}"
        return f"{a.tag}{'?' if a.folder == UNSURE else ''} {a.score:.0%}"

    def _render_page(self) -> None:
        for child in self.grid_frame.winfo_children():
            child.destroy()
        self.thumb_labels.clear()
        items = self.page_items()
        self.captions = [self._caption(a) for a in items]
        for i, (a, caption) in enumerate(zip(items, self.captions)):
            path = a.row.path
            cell = ctk.CTkFrame(self.grid_frame)
            cell.grid(row=i // COLUMNS, column=i % COLUMNS, padx=4, pady=4)
            img = self._thumbs.get(path)
            label = ctk.CTkLabel(cell, text="" if img else "…", image=img, width=THUMB_SIZE,
                                 height=THUMB_SIZE)
            label.pack(padx=3, pady=(3, 0))
            label.bind("<Double-Button-1>", lambda e, p=path: self.open_image(p))
            ctk.CTkLabel(cell, text=caption, font=ctk.CTkFont(size=10)).pack(padx=3, pady=(0, 3))
            self.thumb_labels[path] = label
            if img is None and path not in self._requested:
                self._requested.add(path)
                self._loader_q.put(path)
        self.page_label.configure(text=f"Page {self.page + 1} of {self._pages()}")
        self.prev_btn.configure(state="normal" if self.page else "disabled")
        self.next_btn.configure(state="normal" if self.page < self._pages() - 1 else "disabled")

    def open_image(self, path: str) -> None:
        try:
            os.startfile(path)
        except OSError as e:
            self._status(f"Couldn't open it: {e}")

    # ------------------------------------------------------------------ threads

    def _thumb_worker(self) -> None:
        while True:
            path = self._loader_q.get()
            if path is None:
                return
            try:
                blob = self.index.thumbnail(path)
                pil = Image.open(io.BytesIO(blob)).convert("RGB") if blob else None
            except Exception:
                pil = None
            self._thumb_q.put((path, pil))

    def _poll(self) -> None:
        try:
            while not self._thumb_q.empty():
                path, pil = self._thumb_q.get_nowait()
                if pil is None:
                    continue
                pil.thumbnail((THUMB_SIZE, THUMB_SIZE))
                self._thumbs[path] = ctk.CTkImage(light_image=pil, size=pil.size)
                if path in self.thumb_labels:
                    self.thumb_labels[path].configure(image=self._thumbs[path], text="")
            latest = None
            while not self._events.empty():
                event = self._events.get_nowait()
                if event[0] == "progress":
                    latest = event
                elif event[0] == "done":
                    latest = None
                    self._finish(event[1])
                else:
                    latest = None
                    self._fail(event[1])
            if latest is not None:
                self._status(f"{latest[1]:,} / {latest[2]:,}")
        finally:
            if not self._closed:
                self._poll_job = self.after(POLL_MS, self._poll)

    def _on_close(self) -> None:
        if self._busy:
            self.stop()
            self.after(200, self._on_close)
            return
        self.destroy()

    def destroy(self):
        self._closed = True
        self._stop.set()
        self._loader_q.put(None)
        for job in (self._poll_job, self._slider_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        super().destroy()
