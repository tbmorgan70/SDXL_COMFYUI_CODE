"""
Sorter 3.0 - Modern GUI Interface

Beautiful, compact interface for all sorting operations with real-time progress tracking.
Built on the rock-solid command-line backend for maximum reliability.
"""

import json
import os
import subprocess
import sys
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import customtkinter as ctk
from threading import Thread
import queue
from dataclasses import replace

# Limit size of progress queue to avoid uncontrolled growth
MAX_QUEUE_SIZE = 1000
from pathlib import Path

# Add parent directory to path for imports
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
sys.path.append(parent_dir)

from core.metadata_engine import MetadataExtractor, MetadataAnalyzer
from core.diagnostics import SortLogger
from sorters.checkpoint_sorter import CheckpointSorter
from sorters.lora_stack_sorter import LoRAStackSorter
from sorters.metadata_search import MetadataSearchSorter
from sorters.color_sorter import ColorSorter
from sorters.image_flattener import ImageFlattener
from sorters.metadata_generator import MetadataGenerator
from sorters.image_extractor import (ImageExtractorSorter, CROP_PRESETS,
                                     SUPPORTED_EXTENSIONS, FACE_FRAMING_PRESETS,
                                     DEFAULT_FACE_FRAMING, PDF_MODES)
from sorters.manual_sorter import ManualSorter, IMAGE_EXTENSIONS, TRASH_BUCKET
from sorters.crop_tool import CROP_SIZE_PRESETS, DEFAULT_CROP_PRESET
from crop_editor import CropEditor
from core.image_index import (ImageIndex, IndexCorrupt, rebuild_index,
                              DEFAULT_DB as DEFAULT_INDEX_DB)
from sorters.duplicate_finder import (STRICTNESS, eta_text, find_sets, restore_all,
                                      empty_trash, trash_summary)
from duplicates_window import DuplicatesWindow
from dataset_window import DatasetWindow, default_factory as dataset_default_factory
from sorters.dataset_builder import (CAPTION_FORMATS, DatasetSettings, PROMPTGEN_DEFAULT_DIR,
                                     MANIFEST_NAME, apply_manifest, build_items, is_inside,
                                     load_manifest, safe_dataset_name)
from core.captioner import (MIN_FREE_VRAM_GB, download_wd, free_vram_gb, wd_download_size,
                            wd_present)
from sorters.tag_sorter import (DEFAULT_OUTPUT_NAME as TAG_OUTPUT_NAME, GROUPS as TAG_GROUPS, TAG_MODEL,
                                default_tagger, eligible_rows, tag_missing)
from tag_preview_window import TagPreviewWindow
from sorters.civitai_prep import CivitaiPrep
from core.prompt_scrubber import ensure_user_rules, DEFAULT_RULES_NAME
from version import VERSION as SORTER_VERSION
from sorters.upscaler import (Upscaler, UpscaleSorter, UPSCALE_PRESETS,
                              DEFAULT_UPSCALE_PRESET, TARGET_SIZES,
                              DEFAULT_TARGET_SIZE, OUTPUT_FORMATS,
                              resolve_preset, list_upscale_models,
                              DEFAULT_MODELS_DIR as DEFAULT_UPSCALE_MODELS_DIR)
from PIL import Image

# Find Duplicates: where its index and remembered settings live
DUP_SETTINGS_PATH = Path(current_dir) / "duplicate_finder_settings.json"
CROP_FAVORITES_PATH = Path(current_dir) / "crop_favorites.json"
DUP_INDEX_PATH = DEFAULT_INDEX_DB
DATASET_SETTINGS_PATH = Path(current_dir) / "dataset_builder_settings.json"
# Dataset Builder tagger menu labels -> the value stored in DatasetSettings / the settings file
DATASET_TAGGERS = {"PromptGen (no download)": "promptgen", "WD tagger (better tags)": "wd"}
DATASET_FORMATS = {"Tags + sentence": "tags+sentence", "Tags": "tags", "Sentence": "sentence"}

# Set appearance mode and color theme
ctk.set_appearance_mode("dark")  # "light" or "dark"
ctk.set_default_color_theme("blue")  # "blue", "green", "dark-blue"

class ProgressWindow(ctk.CTkToplevel):
    """Progress tracking window with real-time updates"""
    
    def __init__(self, parent, title="Processing...", output_dir=None):
        super().__init__(parent)
        
        self.title(title)
        self.geometry("500x300")
        self.transient(parent)
        self.grab_set()
        
        # Center window
        self.update_idletasks()
        x = (self.winfo_screenwidth() // 2) - (500 // 2)
        y = (self.winfo_screenheight() // 2) - (300 // 2)
        self.geometry(f"500x300+{x}+{y}")
        
        # Store output directory for "Open Folder" functionality
        self.output_dir = output_dir
        
        # Create UI
        self.setup_ui()
        
        # Progress tracking
        self.current_operation = ""
        self.progress_queue = queue.Queue(maxsize=MAX_QUEUE_SIZE)

        # Start progress checker
        self.check_progress()

    def enqueue(self, item):
        """Safely add an update to the progress queue"""
        try:
            self.progress_queue.put_nowait(item)
        except queue.Full:
            pass
    
    def setup_ui(self):
        # Main frame
        main_frame = ctk.CTkFrame(self)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Title
        self.title_label = ctk.CTkLabel(
            main_frame, 
            text="🚀 Processing Files...", 
            font=ctk.CTkFont(size=20, weight="bold")
        )
        self.title_label.pack(pady=10)
        
        # Current operation
        self.operation_label = ctk.CTkLabel(
            main_frame,
            text="Preparing...",
            font=ctk.CTkFont(size=14)
        )
        self.operation_label.pack(pady=5)
        
        # Progress bar
        self.progress_bar = ctk.CTkProgressBar(main_frame, width=400)
        self.progress_bar.pack(pady=10)
        self.progress_bar.set(0)
        
        # Progress text
        self.progress_label = ctk.CTkLabel(
            main_frame,
            text="0 / 0 files processed",
            font=ctk.CTkFont(size=12)
        )
        self.progress_label.pack(pady=5)
        
        # Current file
        self.file_label = ctk.CTkLabel(
            main_frame,
            text="",
            font=ctk.CTkFont(size=10),
            text_color="gray"
        )
        self.file_label.pack(pady=5)
        
        # Log output
        self.log_text = ctk.CTkTextbox(main_frame, height=100)
        self.log_text.pack(fill="both", expand=True, pady=10)
        
        # Button frame for multiple buttons
        button_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        button_frame.pack(pady=5, fill="x")
        
        # Open Output Folder button (initially hidden)
        self.open_folder_button = ctk.CTkButton(
            button_frame,
            text="📁 Open Output Folder",
            command=self.open_output_folder,
            fg_color="green",
            hover_color="darkgreen"
        )
        # Don't pack it initially - it will be shown on completion
        
        # Cancel/Close button
        self.cancel_button = ctk.CTkButton(
            button_frame,
            text="Cancel",
            command=self.on_cancel,
            fg_color="red",
            hover_color="darkred"
        )
        self.cancel_button.pack(side="right", padx=5)
        
        self.cancelled = False
    
    def update_operation(self, operation):
        self.operation_label.configure(text=operation)
    
    def update_progress(self, completed, total, current_file=""):
        # Ensure completed and total are integers
        try:
            completed = int(completed)
            total = int(total)
        except (ValueError, TypeError):
            # If conversion fails, skip the update
            return
            
        if total > 0:
            progress = completed / total
            self.progress_bar.set(progress)
            self.progress_label.configure(text=f"{completed} / {total} files processed")
        
        if current_file:
            # Truncate long filenames
            if len(current_file) > 50:
                current_file = current_file[:47] + "..."
            self.file_label.configure(text=current_file)
    
    def log_message(self, message):
        self.log_text.insert("end", f"{message}\n")
        self.log_text.see("end")
        self.update()
    
    def check_progress(self):
        """Check for progress updates from the queue"""
        log_batch = []
        try:
            while True:
                update_type, data = self.progress_queue.get_nowait()

                if update_type == "operation":
                    self.update_operation(data)
                elif update_type == "progress":
                    completed, total, current_file = data
                    self.update_progress(completed, total, current_file)
                elif update_type == "log":
                    log_batch.append(data)
                elif update_type == "complete":
                    self.on_complete(data)
                elif update_type == "error":
                    self.on_error(data)

                if len(log_batch) >= 10:
                    self.log_message("\n".join(log_batch))
                    log_batch = []

        except queue.Empty:
            pass

        if log_batch:
            self.log_message("\n".join(log_batch))

        # Schedule next check
        if not self.cancelled:
            self.after(100, self.check_progress)
    
    def on_complete(self, success):
        if success:
            self.title_label.configure(text="✅ Complete!")
            self.operation_label.configure(text="Operation completed successfully")
            self.cancel_button.configure(text="Close", fg_color="green", hover_color="darkgreen")
            
            # Debug logging for output directory
            self.log_message(f"🔍 Debug: output_dir = '{self.output_dir}'")
            if self.output_dir:
                self.log_message(f"🔍 Debug: Directory exists = {os.path.exists(self.output_dir)}")
            
            # Show "Open Output Folder" button if output directory exists
            if self.output_dir and os.path.exists(self.output_dir):
                self.open_folder_button.pack(side="left", padx=5)
                self.update_idletasks()  # Force UI update
                self.log_message("📁 Open Output Folder button added")
            else:
                self.log_message("❌ Open Output Folder button NOT added")
            
            # Remove auto-close to let user decide when to close
        else:
            self.title_label.configure(text="❌ Failed!")
            self.operation_label.configure(text="Operation failed")
            self.cancel_button.configure(text="Close", fg_color="red", hover_color="darkred")
    
    def on_error(self, error_msg):
        self.title_label.configure(text="❌ Error!")
        self.operation_label.configure(text="An error occurred")
        self.log_message(f"ERROR: {error_msg}")
        self.cancel_button.configure(text="Close", fg_color="red", hover_color="darkred")
    
    def open_output_folder(self):
        """Open the output folder in the system file explorer"""
        if self.output_dir and os.path.exists(self.output_dir):
            try:
                # Windows
                if os.name == 'nt':
                    os.startfile(self.output_dir)
                # macOS
                elif sys.platform == 'darwin':
                    os.system(f'open "{self.output_dir}"')
                # Linux and others
                else:
                    os.system(f'xdg-open "{self.output_dir}"')
            except Exception as e:
                messagebox.showerror("Error", f"Could not open folder: {str(e)}")
        else:
            messagebox.showwarning("Warning", "Output folder not found or doesn't exist")
    
    def on_cancel(self):
        self.cancelled = True
        self.destroy()

class TriageWindow(ctk.CTkToplevel):
    """Visual triage: thumbnail gallery + full-size viewer with keyboard-driven
    bucket assignment. Executes moves into bucket subfolders on demand.

    C turns the viewer into the crop editor (Manual Crop); crop_only opens
    the same window for cropping alone, without buckets."""

    PAGE_SIZE = 60
    COLS = 6
    THUMB = 150
    BUCKET_COLORS = ["#4CAF50", "#2196F3", "#FF9800", "#9C27B0"]
    TRASH_COLOR = "#F44336"

    BADGE_COLOR = "#00838F"

    def __init__(self, parent, sorter: ManualSorter, log_fn,
                 crop_only: bool = False, crop_defaults: dict = None):
        super().__init__(parent)
        self.sorter = sorter
        self.log_fn = log_fn
        self.crop_only = crop_only
        self.crop_defaults = dict(crop_defaults or {})
        self.crop_mode = crop_only
        self.crop_editor = None
        self.crop_counts = {}               # Path -> crops saved this session
        self.crop_paths = {}                # Path -> saved crop files, oldest first
        self.crop_saved_total = 0
        self._badges = {}                   # Path -> badge label, current page only
        self._execute_waiting = False
        self._close_waiting = False

        if crop_only:
            self.title(f"✂️ Manual Crop — {sorter.source_dir.name}  ({len(sorter.images)} images)")
        else:
            self.title(f"🖼️ Manual Sort — {sorter.source_dir.name}  ({len(sorter.images)} images)")
        self.geometry("1240x880")

        self.page = 0
        self.current_index = None          # index into sorter.images when in viewer
        self.thumb_cache = {}              # Path -> CTkImage (created in main thread only)
        self.thumb_widgets = {}            # Path -> (cell frame, image label), current page only
        self._viewer_img = None            # keep reference so it isn't GC'd
        self._closing = False
        self._page_token = 0               # invalidates in-flight thumbnail loads on page change
        self._load_queue = queue.Queue()   # worker thread -> main thread handoff

        # Bucket colors: trash always red, others from palette
        self.bucket_colors = {}
        ci = 0
        for b in self.sorter.buckets:
            if b == TRASH_BUCKET:
                self.bucket_colors[b] = self.TRASH_COLOR
            else:
                self.bucket_colors[b] = self.BUCKET_COLORS[ci % len(self.BUCKET_COLORS)]
                ci += 1

        self._build_ui()
        self._show_gallery()
        self._render_page()

        # One key handler: in crop mode the editor gets first refusal
        self.bind("<KeyPress>", self._on_keypress)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self.focus_force)

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        # --- Top bar: bucket buttons + counts ---
        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=10, pady=(10, 5))

        self.bucket_buttons = {}
        self.execute_btn = ctk.CTkButton(
            top, text="🚀 Execute Sort", fg_color="green", hover_color="darkgreen",
            width=130, command=self._execute)
        if not self.crop_only:
            for i, bucket in enumerate(self.sorter.buckets):
                btn = ctk.CTkButton(
                    top,
                    text=f"[{i+1}] {bucket} (0)",
                    fg_color=self.bucket_colors[bucket],
                    hover_color=self.bucket_colors[bucket],
                    width=140,
                    command=lambda b=bucket: self._assign_current(b),
                )
                btn.pack(side="left", padx=4, pady=8)
                self.bucket_buttons[bucket] = btn

            ctk.CTkButton(top, text="[0] Clear", fg_color="#555", width=80,
                          command=lambda: self._assign_current(None)).pack(side="left", padx=4)
            self.execute_btn.pack(side="right", padx=8)
        else:
            ctk.CTkLabel(top, text="✂️ Manual Crop", font=ctk.CTkFont(size=14, weight="bold")
                         ).pack(side="left", padx=10, pady=8)

        self.status_label = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=12))
        self.status_label.pack(side="right", padx=10)

        # --- Page bar (gallery mode) ---
        self.page_bar = ctk.CTkFrame(self)
        self.page_bar.pack(fill="x", padx=10, pady=(0, 5))
        ctk.CTkButton(self.page_bar, text="◀ Prev", width=70,
                      command=lambda: self._change_page(-1)).pack(side="left", padx=4, pady=4)
        self.page_label = ctk.CTkLabel(self.page_bar, text="Page 1")
        self.page_label.pack(side="left", padx=10)
        ctk.CTkButton(self.page_bar, text="Next ▶", width=70,
                      command=lambda: self._change_page(1)).pack(side="left", padx=4)
        if self.crop_only:
            hint = ("Click a thumbnail to crop • drag/scroll to frame • Enter save & next • "
                    "Shift+Enter save & stay • Tab size • O flip • S star size • F face • R reset • "
                    "✂ = show crops • Esc = gallery")
        else:
            hint = ("Click a thumbnail to view • ←/→ navigate • 1-4 assign • 0 clear • "
                    "Del = Trash • C crop (Tab size, O flip) • ✂ = show crops • Esc = gallery")
        ctk.CTkLabel(self.page_bar, text=hint,
                     text_color="#888", font=ctk.CTkFont(size=11)).pack(side="right", padx=10)

        # --- Body: gallery + viewer (swapped) ---
        self.body = ctk.CTkFrame(self)
        self.body.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.gallery = ctk.CTkScrollableFrame(self.body)

        self.viewer = ctk.CTkFrame(self.body)
        self.viewer_label = ctk.CTkLabel(self.viewer, text="")
        self.viewer_label.pack(fill="both", expand=True, pady=(5, 0))
        self.viewer_info = ctk.CTkLabel(self.viewer, text="", font=ctk.CTkFont(size=13, weight="bold"))
        self.viewer_info.pack(pady=6)

        self._update_counts()

    # ------------------------------------------------------------------ gallery

    def _show_gallery(self):
        self.current_index = None
        self.viewer.pack_forget()
        self.gallery.pack(fill="both", expand=True)
        self.page_bar.pack(fill="x", padx=10, pady=(0, 5), before=self.body)

    def _page_count(self):
        return max(1, (len(self.sorter.images) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)

    def _change_page(self, delta):
        if self.current_index is not None:
            return  # viewer mode: pages don't apply
        new_page = max(0, min(self.page + delta, self._page_count() - 1))
        if new_page != self.page:
            self.page = new_page
            self._render_page()

    def _render_page(self):
        for w in self.gallery.winfo_children():
            w.destroy()
        self.thumb_widgets = {}
        self._badges = {}

        start = self.page * self.PAGE_SIZE
        page_paths = self.sorter.images[start:start + self.PAGE_SIZE]
        self.page_label.configure(text=f"Page {self.page + 1} / {self._page_count()}")

        for i, path in enumerate(page_paths):
            # Outer frame acts as the colored "assignment border"
            cell = ctk.CTkFrame(self.gallery, fg_color=self._border_for(path), corner_radius=6)
            cell.grid(row=i // self.COLS, column=i % self.COLS, padx=5, pady=5)

            lbl = ctk.CTkLabel(cell, text="…", width=self.THUMB, height=self.THUMB,
                               fg_color="#333", corner_radius=4)
            lbl.pack(padx=3, pady=3)

            for w in (cell, lbl):
                w.bind("<Button-1>", lambda e, idx=start + i: self._open_viewer(idx))

            self.thumb_widgets[path] = (cell, lbl)
            self._refresh_badge(path)

        # Load PIL thumbnails in a worker thread; a main-thread poller creates
        # the CTkImages (Tk image objects must be touched from the main thread only).
        self._page_token += 1
        token = self._page_token
        self._pending_thumbs = len(page_paths)
        Thread(target=self._load_thumbs, args=(list(page_paths), token), daemon=True).start()
        self.after(50, self._poll_thumbs, token)

    def _border_for(self, path):
        bucket = self.sorter.get_assignment(path)
        return self.bucket_colors[bucket] if bucket else "#333"

    def _load_thumbs(self, paths, token):
        """Worker thread: decode images to PIL thumbnails, hand off via queue."""
        for path in paths:
            if self._closing or token != self._page_token:
                return
            if path in self.thumb_cache:
                self._load_queue.put((token, path, "CACHED"))
                continue
            try:
                img = Image.open(path)
                img.thumbnail((self.THUMB, self.THUMB))
                self._load_queue.put((token, path, img.convert("RGB")))
            except Exception:
                self._load_queue.put((token, path, None))

    def _poll_thumbs(self, token):
        """Main thread: drain the queue, create CTkImages, update labels."""
        if self._closing or token != self._page_token:
            return
        try:
            while True:
                item_token, path, pil = self._load_queue.get_nowait()
                if item_token != token:
                    continue  # stale page
                self._pending_thumbs -= 1

                pair = self.thumb_widgets.get(path)
                if pair is None:
                    continue
                cell, lbl = pair
                if not lbl.winfo_exists():
                    continue

                if pil is None:
                    lbl.configure(text="⚠️")
                    continue

                if pil == "CACHED":
                    img = self.thumb_cache[path]
                else:
                    img = ctk.CTkImage(light_image=pil, size=pil.size)
                    self.thumb_cache[path] = img
                lbl.configure(image=img, text="")
        except queue.Empty:
            pass

        if self._pending_thumbs > 0:
            self.after(50, self._poll_thumbs, token)

    # ------------------------------------------------------------------ viewer

    def _open_viewer(self, index):
        self.current_index = index
        self.gallery.pack_forget()
        self.page_bar.pack_forget()
        self.viewer.pack(fill="both", expand=True)
        self._pack_viewer_body()
        self._show_current()

    def _pack_viewer_body(self):
        """Show either the plain image label or the crop editor in the viewer."""
        if self.crop_mode:
            self._ensure_editor()
            self.viewer_label.pack_forget()
            if not self.crop_editor.winfo_manager():
                self.crop_editor.pack(fill="both", expand=True, before=self.viewer_info)
        else:
            if self.crop_editor is not None:
                self.crop_editor.pack_forget()
            if not self.viewer_label.winfo_manager():
                self.viewer_label.pack(fill="both", expand=True, pady=(5, 0), before=self.viewer_info)

    def _ensure_editor(self):
        if self.crop_editor is not None:
            return
        d = self.crop_defaults
        self.crop_editor = CropEditor(
            self.viewer,
            preset_label=d.get("preset", DEFAULT_CROP_PRESET),
            ai_enabled=d.get("ai", True),
            model_path=d.get("model"),
            face_detector_factory=d.get("face_detector_factory"),
            upscaler_factory=d.get("upscaler_factory"),
            on_saved=self._on_crop_saved,
            on_error=self._on_crop_error,
            on_advance=self._advance_after_crop,
            log=self.log_fn,
            models_dir=d.get("models_dir"),
            output_root=d.get("output_root"),
            favorites_path=d.get("favorites_path"),
        )

    def _advance_after_crop(self):
        """Enter in the crop editor. Triage only moves on once the image has a
        bucket, so a crop never leaves its source unsorted behind you."""
        path = self.sorter.images[self.current_index] if self.current_index is not None else None
        if self.crop_only or path is None or self.sorter.get_assignment(path):
            self._nav(1)
        else:
            self._update_viewer_info(path)

    def _set_crop_mode(self, on: bool):
        self.crop_mode = on
        if self.current_index is not None:
            self._pack_viewer_body()
            self._show_current()

    def _show_current(self):
        if self.current_index is None or not self.sorter.images:
            return
        path = self.sorter.images[self.current_index]

        if self.crop_mode:
            n = len(self.sorter.images)
            nxt = self.sorter.images[(self.current_index + 1) % n] if n > 1 else None
            self.crop_editor.load(path, prefetch=nxt)
            self._update_viewer_info(path)
            return

        try:
            img = Image.open(path).convert("RGB")
        except Exception as e:
            self.viewer_info.configure(text=f"⚠️ Cannot open {path.name}: {e}")
            return

        # Fit to available area
        max_w = max(400, self.winfo_width() - 60)
        max_h = max(300, self.winfo_height() - 220)
        scale = min(max_w / img.width, max_h / img.height, 1.0)
        size = (int(img.width * scale), int(img.height * scale))

        self._viewer_img = ctk.CTkImage(light_image=img, size=size)
        self.viewer_label.configure(image=self._viewer_img, text="")
        self._update_viewer_info(path)

    def _update_viewer_info(self, path):
        crops = self.crop_counts.get(path, 0)
        cut = f"   ✂ {crops}" if crops else ""
        if self.crop_only:
            self.viewer_info.configure(
                text=f"{self.current_index + 1} / {len(self.sorter.images)}   {path.name}{cut}",
                text_color="#aaa")
            return
        bucket = self.sorter.get_assignment(path)
        tag = f"  →  {bucket}" if bucket else "  →  (unassigned)"
        if not bucket and self.crop_mode:
            tag += "  — pick a bucket (1-4) to move on"
        color = self.bucket_colors.get(bucket, "#aaa") if bucket else "#aaa"
        self.viewer_info.configure(
            text=f"{self.current_index + 1} / {len(self.sorter.images)}   {path.name}{tag}{cut}",
            text_color=color,
        )

    def _nav(self, delta):
        if self.current_index is None:
            return
        n = len(self.sorter.images)
        if n == 0:
            return
        self.current_index = (self.current_index + delta) % n
        self._show_current()

    # ------------------------------------------------------------------ keys + crops

    def _on_keypress(self, event):
        k = event.keysym
        if (self.crop_mode and self.current_index is not None
                and self.crop_editor is not None and self.crop_editor.handle_key(event)):
            return "break"
        if k == "Right":
            self._nav(1)
        elif k == "Left":
            self._nav(-1)
        elif k == "Escape":
            if self.crop_mode and not self.crop_only and self.current_index is not None:
                self._set_crop_mode(False)
            else:
                self._show_gallery()
        elif k in ("c", "C"):
            if not self.crop_only and self.current_index is not None:
                self._set_crop_mode(not self.crop_mode)
        elif k == "Prior":
            self._change_page(-1)
        elif k == "Next":
            self._change_page(1)
        elif self.crop_only:
            return None
        elif k == "Delete":
            self._assign_key(len(self.sorter.buckets))
        elif k.isdigit():
            self._assign_key(int(k))
        else:
            return None
        return "break"

    def _on_crop_saved(self, path, result):
        self.crop_counts[path] = self.crop_counts.get(path, 0) + 1
        self.crop_paths.setdefault(path, []).append(result.path)
        self.crop_saved_total += 1
        self._refresh_badge(path)
        self._update_counts()
        if self.current_index is not None and self.sorter.images[self.current_index] == path:
            self._update_viewer_info(path)
        self.log_fn(f"✂ Cropped {path.name} → {result.path.parent.name}/{result.path.name}"
                    f" ({result.method})")

    def _on_crop_error(self, path, message):
        pass    # the editor has already shown and logged it

    def _refresh_badge(self, path):
        n = self.crop_counts.get(path, 0)
        pair = self.thumb_widgets.get(path)
        if not n or pair is None or not pair[0].winfo_exists():
            return
        badge = self._badges.get(path)
        if badge is not None and badge.winfo_exists():
            badge.configure(text=f"✂ {n}")
            return
        badge = ctk.CTkLabel(pair[0], text=f"✂ {n}", fg_color=self.BADGE_COLOR, text_color="white",
                             corner_radius=4, height=18, font=ctk.CTkFont(size=11, weight="bold"),
                             cursor="hand2")
        badge.place(relx=1.0, rely=0.0, x=-6, y=6, anchor="ne")
        badge.bind("<Button-1>", lambda e, p=path: self._show_crops(p))
        self._badges[path] = badge

    def _show_crops(self, path):
        """Open Explorer on this image's most recent crop."""
        crops = [c for c in self.crop_paths.get(path, []) if c.exists()]
        if crops:
            subprocess.Popen(["explorer", "/select,", str(crops[-1])])
        else:
            self.log_fn(f"✂ No saved crops of {path.name} were found on disk")
        return "break"

    # ------------------------------------------------------------------ assignment

    def _assign_key(self, num):
        """Handle number key: 0 clears, 1..N assigns bucket by index."""
        if self.current_index is None:
            return
        if num == 0:
            self._assign_current(None)
        elif 1 <= num <= len(self.sorter.buckets):
            self._assign_current(self.sorter.buckets[num - 1])

    def _assign_current(self, bucket):
        if self.current_index is None:
            return
        path = self.sorter.images[self.current_index]
        self.sorter.assign(path, bucket)
        self._update_counts()

        # Refresh thumbnail border if it's on the current page
        pair = self.thumb_widgets.get(path)
        if pair is not None and pair[0].winfo_exists():
            pair[0].configure(fg_color=self._border_for(path))

        if bucket is not None:
            self._nav(1)  # auto-advance after assignment
        elif self.crop_mode:
            self._update_viewer_info(path)   # reloading would reset the framing
        else:
            self._show_current()

    def _update_counts(self):
        n = self.crop_saved_total
        crops = f"{n} crop{'' if n == 1 else 's'}"
        if self.crop_only:
            self.status_label.configure(text=f"{crops} saved")
            return
        counts = self.sorter.counts()
        for i, bucket in enumerate(self.sorter.buckets):
            self.bucket_buttons[bucket].configure(text=f"[{i+1}] {bucket} ({counts[bucket]})")
        assigned = len(self.sorter.assignments)
        cut = f"  •  ✂ {crops}" if n else ""
        self.status_label.configure(
            text=f"{assigned} assigned / {counts['unassigned']} remaining{cut}")

    # ------------------------------------------------------------------ execute

    def _execute(self):
        if not self.sorter.assignments:
            messagebox.showinfo("Nothing to do", "No images have been assigned to buckets yet.", parent=self)
            return

        # A queued crop still reads its source; moving it first would fail the crop
        pending = self.crop_editor.pending_saves() if self.crop_editor is not None else 0
        if pending:
            self.status_label.configure(text=f"Waiting for {pending} crop saves…")
            if not self._execute_waiting:
                self._execute_waiting = True
                self.after(200, self._execute_retry)
            return

        counts = self.sorter.counts()
        summary = "\n".join(
            f"   {b}: {counts[b]} images" for b in self.sorter.buckets if counts[b] > 0)
        if not messagebox.askyesno(
                "Execute Manual Sort",
                f"Move {len(self.sorter.assignments)} images into bucket folders?\n\n{summary}\n\n"
                f"Unassigned images ({counts['unassigned']}) stay where they are.",
                parent=self):
            return

        self.execute_btn.configure(state="disabled", text="Moving...")

        def run():
            results = self.sorter.execute()
            self.after(0, self._on_executed, results)

        Thread(target=run, daemon=True).start()

    def _execute_retry(self):
        self._execute_waiting = False
        self._execute()

    def _on_executed(self, results):
        moved_total = sum(results["moved"].values())
        moved_paths = set(self.sorter.assignments.keys())

        # Drop moved images from the working set
        self.sorter.images = [p for p in self.sorter.images if p not in moved_paths]
        self.sorter.assignments = {}

        self.execute_btn.configure(state="normal", text="🚀 Execute Sort")
        self._update_counts()

        msg = f"Moved {moved_total} images into bucket folders.\n\nRemaining unsorted: {len(self.sorter.images)}"
        if results["errors"]:
            msg += f"\n\n⚠️ {len(results['errors'])} errors — see session log."
        messagebox.showinfo("Sort Complete", msg, parent=self)
        self.log_fn(f"🖼️ Manual sort executed: {results['moved']}")

        # Back to gallery on a valid page
        self.page = min(self.page, self._page_count() - 1)
        self._show_gallery()
        self._render_page()

    def _on_close(self):
        pending = self.crop_editor.pending_saves() if self.crop_editor is not None else 0
        if pending:
            self.status_label.configure(text=f"Finishing {pending} saves…")
            if not self._close_waiting:      # more clicks don't add more retries
                self._close_waiting = True
                self.after(200, self._close_retry)
            return
        if self.sorter.assignments:
            if not messagebox.askyesno(
                    "Unsaved assignments",
                    f"{len(self.sorter.assignments)} images are assigned but not yet moved.\n"
                    "Close anyway and lose these assignments?",
                    parent=self):
                return
        self._closing = True
        if self.crop_editor is not None:
            self.crop_editor.shutdown()
        self.destroy()

    def _close_retry(self):
        self._close_waiting = False
        self._on_close()


class SorterGUI(ctk.CTk):
    """Main Sorter 2.0 GUI Application - Compact Design"""
    
    def __init__(self):
        super().__init__()
        
        # Configure window - compact size like unified_sorter
        self.title(f"🚀 Sorter {SORTER_VERSION} - Advanced ComfyUI Image Organizer")
        self._app_closing = False
        self.protocol("WM_DELETE_WINDOW", self._on_app_close)
        self.geometry("750x700")
        
        # Center window
        self.update_idletasks()
        x = (self.winfo_screenwidth() // 2) - (750 // 2)
        y = (self.winfo_screenheight() // 2) - (700 // 2)
        self.geometry(f"750x700+{x}+{y}")
        
        # Initialize logger
        self.logger = SortLogger()
        
        # Initialize variables
        self.source_dir = r"D:\ComfyUI_windows_portable\ComfyUI\output"
        self.output_dir = ""
        self.current_operation = None
        
        # Setup UI
        self.setup_ui()
    
    def setup_ui(self):
        # Configure main padding
        self.configure(padx=20, pady=20)
        
        # Header - compact
        header_frame = ctk.CTkFrame(self, corner_radius=10)
        header_frame.pack(fill="x", pady=(0, 15))
        
        self.title_label = ctk.CTkLabel(
            header_frame,
            text=f"🚀 Sorter {SORTER_VERSION} - ComfyUI Image Organizer",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        self.title_label.pack(pady=15)
        
        # Mode Selection - like unified_sorter
        mode_frame = ctk.CTkFrame(self, corner_radius=10)
        mode_frame.pack(fill="x", pady=(0, 15))
        
        mode_inner = ctk.CTkFrame(mode_frame)
        mode_inner.pack(fill="x", padx=15, pady=15)
        
        ctk.CTkLabel(mode_inner, text="Sort Mode:", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")
        
        self.mode_var = ctk.StringVar(value="Sort by Checkpoint")
        self.mode_menu = ctk.CTkOptionMenu(
            mode_inner, 
            variable=self.mode_var,
            values=["Sort by Checkpoint", "Sort by LoRA Stack", "Search & Sort", "Sort by Color", "Sort by Tag", "Flatten Images", "Extract Images", "AI Upscale", "Manual Sort (Triage)", "Manual Crop", "Find Duplicates", "Dataset Builder", "Civitai Prep", "Generate Metadata", "View Session Logs"],
            command=self._switch_mode
        )
        self.mode_menu.pack(side="left", padx=(10, 0))
        
        # Dynamic form area
        self.forms_frame = ctk.CTkFrame(self, corner_radius=10)
        self.forms_frame.pack(fill="x", pady=(0, 15))
        
        # Individual mode frames
        self.checkpoint_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.lora_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.search_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.color_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.tag_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.flatten_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.extract_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.manual_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.crop_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.dup_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.dataset_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.civitai_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.upscale_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.metadata_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)
        self.logs_frame = ctk.CTkFrame(self.forms_frame, corner_radius=10)

        # Build all forms
        self._build_checkpoint_form()
        self._build_lora_form()
        self._build_search_form()
        self._build_color_form()
        self._build_tag_form()
        self._build_flatten_form()
        self._build_extract_form()
        self._build_manual_form()
        self._build_crop_form()
        self._build_dup_form()
        self._build_dataset_form()
        self._build_civitai_form()
        self._build_upscale_form()
        self._build_metadata_form()
        self._build_logs_form()
        
        # Run button
        self.run_btn = ctk.CTkButton(
            self, 
            text="🚀 Run Operation",
            font=ctk.CTkFont(size=16, weight="bold"),
            height=40,
            command=self.run_operation
        )
        self.run_btn.pack(fill="x", pady=(0, 15))
        
        # Status/Log area - compact
        self.status_frame = ctk.CTkFrame(self, corner_radius=10)
        self.status_frame.pack(fill="both", expand=True)
        
        ctk.CTkLabel(
            self.status_frame, 
            text="� Status Log:", 
            font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=15, pady=(15, 5))
        
        self.status_text = ctk.CTkTextbox(self.status_frame, height=150)
        self.status_text.pack(fill="both", expand=True, padx=15, pady=(0, 15))
        
        # Initialize with first mode
        self._switch_mode("Sort by Checkpoint")
        self.log_message(f"🚀 Sorter {SORTER_VERSION} initialized. Select your sorting mode and configure options.")
    
    def _build_checkpoint_form(self):
        """Build checkpoint sorting form - matches main.py exactly"""
        # Source directory
        src_row = ctk.CTkFrame(self.checkpoint_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Source Directory", command=lambda: self._choose_directory("source")).pack(side="left")
        self.checkpoint_src_label = ctk.CTkLabel(src_row, text="output", text_color="#888")
        self.checkpoint_src_label.pack(side="left", padx=(10, 0))
        
        # Output directory
        out_row = ctk.CTkFrame(self.checkpoint_frame)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Select Output Directory (Optional)", command=lambda: self._choose_directory("output")).pack(side="left")
        self.checkpoint_out_label = ctk.CTkLabel(out_row, text="Will create 'sorted' subfolder if not set", text_color="#888")
        self.checkpoint_out_label.pack(side="left", padx=(10, 0))
        
        # Options row 1
        opts1 = ctk.CTkFrame(self.checkpoint_frame)
        opts1.pack(fill="x", padx=15, pady=5)
        
        self.checkpoint_move_var = ctk.BooleanVar(value=False)
        self.checkpoint_metadata_var = ctk.BooleanVar(value=True)
        self.checkpoint_rename_var = ctk.BooleanVar(value=False)
        self.checkpoint_civitai_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(opts1, text="Move files (instead of copy)", variable=self.checkpoint_move_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="Create metadata files", variable=self.checkpoint_metadata_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="Rename files", variable=self.checkpoint_rename_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="🏷️ Civitai Prep", variable=self.checkpoint_civitai_var).pack(side="left")
        
        # Rename options row
        rename_row = ctk.CTkFrame(self.checkpoint_frame)
        rename_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(rename_row, text="Rename Prefix:").pack(side="left")
        self.checkpoint_prefix_entry = ctk.CTkEntry(rename_row, width=150, placeholder_text="e.g. nova_skyrift")
        self.checkpoint_prefix_entry.pack(side="left", padx=(10, 20))
        
        # Grouping options
        group_row = ctk.CTkFrame(self.checkpoint_frame)
        group_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(group_row, text="Grouping:").pack(side="left")
        self.checkpoint_grouping_var = ctk.StringVar(value="Checkpoint Only")
        group_menu = ctk.CTkOptionMenu(group_row, variable=self.checkpoint_grouping_var,
                                     values=["Checkpoint Only", "Checkpoint + LoRA Stack"])
        group_menu.pack(side="left", padx=(10, 0))
        
        # Info
        info_label = ctk.CTkLabel(self.checkpoint_frame, 
                                 text="🎯 Organizes images by their base checkpoint models. Your #1 priority feature!",
                                 text_color="#aaa", font=ctk.CTkFont(size=11))
        info_label.pack(padx=15, pady=(5, 15))
    
    def _build_lora_form(self):
        """Build LoRA stack sorting form"""
        # Source directory
        src_row = ctk.CTkFrame(self.lora_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Source Directory", command=lambda: self._choose_directory("source")).pack(side="left")
        self.lora_src_label = ctk.CTkLabel(src_row, text="output", text_color="#888")
        self.lora_src_label.pack(side="left", padx=(10, 0))
        
        # Output directory
        out_row = ctk.CTkFrame(self.lora_frame)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Select Output Directory (Optional)", command=lambda: self._choose_directory("output")).pack(side="left")
        self.lora_out_label = ctk.CTkLabel(out_row, text="Will create 'lora_sorted' subfolder if not set", text_color="#888")
        self.lora_out_label.pack(side="left", padx=(10, 0))
        
        # Options row 1
        opts1 = ctk.CTkFrame(self.lora_frame)
        opts1.pack(fill="x", padx=15, pady=5)
        
        self.lora_move_var = ctk.BooleanVar(value=False)
        self.lora_metadata_var = ctk.BooleanVar(value=True)
        self.lora_rename_var = ctk.BooleanVar(value=False)
        self.lora_civitai_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(opts1, text="Move files", variable=self.lora_move_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="Create metadata files", variable=self.lora_metadata_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="Rename files", variable=self.lora_rename_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="🏷️ Civitai Prep", variable=self.lora_civitai_var).pack(side="left")
        
        # Rename row
        rename_row = ctk.CTkFrame(self.lora_frame)
        rename_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(rename_row, text="Rename Prefix:").pack(side="left")
        self.lora_prefix_entry = ctk.CTkEntry(rename_row, width=150, placeholder_text="e.g. lora_stack")
        self.lora_prefix_entry.pack(side="left", padx=(10, 20))
        
        # Info
        info_label = ctk.CTkLabel(self.lora_frame, 
                                 text="🎨 Sorts images purely by LoRA combinations - ignores checkpoints, VAE, and other settings",
                                 text_color="#aaa", font=ctk.CTkFont(size=11))
        info_label.pack(padx=15, pady=(5, 15))
    
    def _build_search_form(self):
        """Build search & sort form"""
        # Source directory
        src_row = ctk.CTkFrame(self.search_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Source Directory", command=lambda: self._choose_directory("source")).pack(side="left")
        self.search_src_label = ctk.CTkLabel(src_row, text="output", text_color="#888")
        self.search_src_label.pack(side="left", padx=(10, 0))
        
        # Search terms
        search_row = ctk.CTkFrame(self.search_frame)
        search_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(search_row, text="Search Terms:").pack(side="left")
        self.search_entry = ctk.CTkEntry(search_row, width=300, placeholder_text="Enter search terms (comma-separated)")
        self.search_entry.pack(side="left", padx=(10, 0))
        
        # Search mode
        mode_row = ctk.CTkFrame(self.search_frame)
        mode_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(mode_row, text="Search Mode:").pack(side="left")
        self.search_mode_var = ctk.StringVar(value="Any term (OR)")
        search_menu = ctk.CTkOptionMenu(mode_row, variable=self.search_mode_var,
                                      values=["Any term (OR)", "All terms (AND)", "Exact match"])
        search_menu.pack(side="left", padx=(10, 20))
        
        self.search_case_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(mode_row, text="Case sensitive", variable=self.search_case_var).pack(side="left")
        
        # Output directory
        out_row = ctk.CTkFrame(self.search_frame)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Select Output Directory (Optional)", command=lambda: self._choose_directory("output")).pack(side="left")
        self.search_out_label = ctk.CTkLabel(out_row, text="Will create 'search_results' subfolder if not set", text_color="#888")
        self.search_out_label.pack(side="left", padx=(10, 0))
        
        # Options
        opts = ctk.CTkFrame(self.search_frame)
        opts.pack(fill="x", padx=15, pady=5)
        self.search_move_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts, text="Move files (instead of copy)", variable=self.search_move_var).pack(side="left")
        
        # Info
        info_label = ctk.CTkLabel(self.search_frame, 
                                 text="🔍 Find images by metadata content - LoRAs, prompts, settings, etc.",
                                 text_color="#aaa", font=ctk.CTkFont(size=11))
        info_label.pack(padx=15, pady=(5, 15))
    
    def _build_color_form(self):
        """Build color sorting form"""
        # Source directory
        src_row = ctk.CTkFrame(self.color_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Source Directory", command=lambda: self._choose_directory("source")).pack(side="left")
        self.color_src_label = ctk.CTkLabel(src_row, text="output", text_color="#888")
        self.color_src_label.pack(side="left", padx=(10, 0))
        
        # Output directory
        out_row = ctk.CTkFrame(self.color_frame)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Select Output Directory (Optional)", command=lambda: self._choose_directory("output")).pack(side="left")
        self.color_out_label = ctk.CTkLabel(out_row, text="Will create 'color_sorted' subfolder if not set", text_color="#888")
        self.color_out_label.pack(side="left", padx=(10, 0))
        
        # Options row 1
        opts1 = ctk.CTkFrame(self.color_frame)
        opts1.pack(fill="x", padx=15, pady=5)
        
        self.color_move_var = ctk.BooleanVar(value=False)
        self.color_metadata_var = ctk.BooleanVar(value=True)
        self.color_rename_var = ctk.BooleanVar(value=False)
        self.color_civitai_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(opts1, text="Move files", variable=self.color_move_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="Create metadata files", variable=self.color_metadata_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="Rename files", variable=self.color_rename_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts1, text="🏷️ Civitai Prep", variable=self.color_civitai_var).pack(side="left")
        
        # Rename prefix row
        opts2 = ctk.CTkFrame(self.color_frame)
        opts2.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(opts2, text="Prefix:").pack(side="left")
        self.color_prefix_entry = ctk.CTkEntry(opts2, width=120, placeholder_text="e.g. myproject")
        self.color_prefix_entry.pack(side="left", padx=(5, 20))

        # Tuning sliders — each row: name, slider, live % readout
        def _slider_row(label, default, tooltip):
            row = ctk.CTkFrame(self.color_frame)
            row.pack(fill="x", padx=15, pady=2)
            ctk.CTkLabel(row, text=label, width=140, anchor="w").pack(side="left")
            var = ctk.DoubleVar(value=default)
            readout = ctk.CTkLabel(row, text=f"{default:.0%}", width=45)
            slider = ctk.CTkSlider(
                row, from_=0.0, to=1.0, variable=var, width=220,
                command=lambda v, r=readout: r.configure(text=f"{v:.0%}"))
            slider.pack(side="left", padx=(5, 5))
            readout.pack(side="left")
            ctk.CTkLabel(row, text=tooltip, text_color="#888",
                         font=ctk.CTkFont(size=10)).pack(side="left", padx=(10, 0))
            return var

        self.color_black_var = _slider_row(
            "Black level", 0.12, "darker than this = black")
        self.color_white_var = _slider_row(
            "White level", 0.90, "brighter than this (and colorless) = white")
        self.color_graysat_var = _slider_row(
            "Color purity", 0.15, "below this saturation = gray, not a color")
        self.color_neutral_var = _slider_row(
            "Neutral dominance", 0.75, "% black/white/gray needed to beat the top color")

        # People mode toggle
        people_row = ctk.CTkFrame(self.color_frame)
        people_row.pack(fill="x", padx=15, pady=(5, 2))
        self.color_people_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(people_row, text="🧍 People mode", variable=self.color_people_var).pack(side="left")
        ctk.CTkLabel(people_row,
                     text="ignore skin: sort by clothes & room instead of Brown (close-ups in black → Black)",
                     text_color="#888", font=ctk.CTkFont(size=10)).pack(side="left", padx=(10, 0))

        # Info
        info_label = ctk.CTkLabel(self.color_frame,
                                 text="🌈 Sorts by the strongest color unless the image is mostly neutral — lower Neutral dominance to favor Black/White/Gray less",
                                 text_color="#aaa", font=ctk.CTkFont(size=11))
        info_label.pack(padx=15, pady=(5, 15))
    
    def _build_tag_form(self):
        """Build the Sort by Tag form."""
        self._tag_factory = default_tagger
        f = self.tag_frame
        src_row = ctk.CTkFrame(f)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Source Directory",
                      command=lambda: self._choose_directory("source")).pack(side="left")
        self.tag_src_label = ctk.CTkLabel(src_row, text="No folder selected", text_color="#888")
        self.tag_src_label.pack(side="left", padx=(10, 0))

        self.tag_out_entry = self._output_row(f, f"'{TAG_OUTPUT_NAME}' inside the source folder")

        opts = ctk.CTkFrame(f)
        opts.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(opts, text="Sort by:").pack(side="left")
        self.tag_group_var = ctk.StringVar(value=next(iter(TAG_GROUPS)))
        self.tag_group_menu = ctk.CTkOptionMenu(opts, variable=self.tag_group_var, values=list(TAG_GROUPS))
        self.tag_group_menu.pack(side="left", padx=(10, 20))
        self.tag_move_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts, text="Move files", variable=self.tag_move_var).pack(side="left")

        ctk.CTkLabel(
            f,
            text="🏷️ Sorts by what is in the picture, subfolders included. Pictures are tagged once (GPU), then\n"
                 "you see every folder with thumbnails before anything is copied or moved. Weak matches go to\n"
                 "Unsure. Shape and Size need no tagging.",
            text_color="#aaa", font=ctk.CTkFont(size=11), justify="left",
        ).pack(padx=15, pady=(5, 15), anchor="w")

    def _build_flatten_form(self):
        """Build flatten images form"""
        # Source directory
        src_row = ctk.CTkFrame(self.flatten_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Nested Source Directory", command=lambda: self._choose_directory("source")).pack(side="left")
        self.flatten_src_label = ctk.CTkLabel(src_row, text="output", text_color="#888")
        self.flatten_src_label.pack(side="left", padx=(10, 0))
        
        # Output directory
        out_row = ctk.CTkFrame(self.flatten_frame)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Select Output Directory (Optional)", command=lambda: self._choose_directory("output")).pack(side="left")
        self.flatten_out_label = ctk.CTkLabel(out_row, text="Will create 'flattened' subfolder if not set", text_color="#888")
        self.flatten_out_label.pack(side="left", padx=(10, 0))
        
        # Options
        opts = ctk.CTkFrame(self.flatten_frame)
        opts.pack(fill="x", padx=15, pady=5)
        
        self.flatten_move_var = ctk.BooleanVar(value=False)
        self.flatten_remove_empty_var = ctk.BooleanVar(value=True)
        
        ctk.CTkCheckBox(opts, text="Move files (instead of copy)", variable=self.flatten_move_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts, text="Remove empty directories", variable=self.flatten_remove_empty_var).pack(side="left")
        
        # Info
        info_label = ctk.CTkLabel(self.flatten_frame, 
                                 text="📂 Consolidates all images from nested folders into a single directory",
                                 text_color="#aaa", font=ctk.CTkFont(size=11))
        info_label.pack(padx=15, pady=(5, 15))
    
    def _build_logs_form(self):
        """Build view logs form"""
        info_frame = ctk.CTkFrame(self.logs_frame)
        info_frame.pack(fill="both", expand=True, padx=15, pady=15)
        
        ctk.CTkLabel(info_frame, 
                    text="📊 View Previous Session Logs",
                    font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(10, 20))
        
        ctk.CTkLabel(info_frame, 
                    text="Click 'Run Operation' to view your previous sorting session logs.\n" +
                         "Logs contain detailed information about:\n" +
                         "• Files processed and results\n" +
                         "• Any errors encountered\n" +
                         "• Performance statistics",
                    font=ctk.CTkFont(size=12),
                    text_color="#aaa").pack(pady=10)

    def _build_extract_form(self):
        """Build the Extract Images form."""
        PRESET_LABELS = list(CROP_PRESETS.keys())

        # --- Source: files or directory ---
        src_row = ctk.CTkFrame(self.extract_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))

        def _pick_files():
            files = filedialog.askopenfilenames(
                title="Select files to extract from",
                filetypes=[
                    ("All supported", " ".join(f"*{e}" for e in sorted(SUPPORTED_EXTENSIONS))),
                    ("PDF", "*.pdf"), ("EPUB", "*.epub"),
                    ("MOBI/AZW", "*.mobi *.azw *.azw3"),
                    ("Comic archives", "*.cbr *.cbz *.cb7 *.cbt"),
                    ("Archives", "*.zip *.rar *.7z *.tar"),
                    ("All files", "*.*"),
                ]
            )
            if files:
                self._extract_input_paths = list(files)
                short = f"{len(files)} file(s) selected" if len(files) > 1 else Path(files[0]).name
                self.extract_src_label.configure(text=short)
                self.log_message(f"📦 Extract source: {short}")

        def _pick_src_dir():
            d = filedialog.askdirectory(title="Select source directory")
            if d:
                self._extract_input_paths = [d]
                self.extract_src_label.configure(text=os.path.basename(d))
                self.log_message(f"📦 Extract source directory: {d}")

        ctk.CTkButton(src_row, text="📄 Select File(s)", command=_pick_files, width=140).pack(side="left", padx=(0, 5))
        ctk.CTkButton(src_row, text="📁 Select Directory", command=_pick_src_dir, width=140).pack(side="left")
        self.extract_src_label = ctk.CTkLabel(src_row, text="No source selected", text_color="#888")
        self.extract_src_label.pack(side="left", padx=(10, 0))

        # --- Output directory ---
        out_row = ctk.CTkFrame(self.extract_frame)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Output Directory (Optional)",
                      command=lambda: self._choose_directory("output"), width=210).pack(side="left")
        self.extract_out_label = ctk.CTkLabel(out_row, text="extracted_images", text_color="#888")
        self.extract_out_label.pack(side="left", padx=(10, 0))

        # --- Folder prefix + min dimensions ---
        opts_row = ctk.CTkFrame(self.extract_frame)
        opts_row.pack(fill="x", padx=15, pady=5)

        ctk.CTkLabel(opts_row, text="Folder prefix:").pack(side="left")
        self.extract_prefix_entry = ctk.CTkEntry(opts_row, width=120, placeholder_text="optional")
        self.extract_prefix_entry.pack(side="left", padx=(5, 20))

        ctk.CTkLabel(opts_row, text="Min W:").pack(side="left")
        self.extract_min_w = ctk.CTkEntry(opts_row, width=55, placeholder_text="512")
        self.extract_min_w.pack(side="left", padx=(5, 10))

        ctk.CTkLabel(opts_row, text="Min H:").pack(side="left")
        self.extract_min_h = ctk.CTkEntry(opts_row, width=55, placeholder_text="512")
        self.extract_min_h.pack(side="left", padx=5)

        # --- Crop preset ---
        crop_row = ctk.CTkFrame(self.extract_frame)
        crop_row.pack(fill="x", padx=15, pady=5)

        ctk.CTkLabel(crop_row, text="Crop preset:").pack(side="left")
        self.extract_crop_var = ctk.StringVar(value=PRESET_LABELS[0])
        self.extract_crop_menu = ctk.CTkOptionMenu(
            crop_row,
            variable=self.extract_crop_var,
            values=PRESET_LABELS,
            command=self._on_crop_preset_change,
            width=250,
        )
        self.extract_crop_menu.pack(side="left", padx=(10, 15))

        ctk.CTkLabel(crop_row, text="Mode:").pack(side="left")
        self.extract_crop_mode_var = ctk.StringVar(value="center")
        self.extract_crop_mode_menu = ctk.CTkOptionMenu(
            crop_row,
            variable=self.extract_crop_mode_var,
            values=["center", "face"],
            width=100,
        )
        self.extract_crop_mode_menu.pack(side="left", padx=(5, 10))

        ctk.CTkLabel(crop_row, text="Framing:").pack(side="left")
        self.extract_framing_var = ctk.StringVar(value=DEFAULT_FACE_FRAMING)
        ctk.CTkOptionMenu(crop_row, variable=self.extract_framing_var,
                          values=list(FACE_FRAMING_PRESETS.keys()),
                          width=210).pack(side="left", padx=(5, 10))

        self.extract_upscale_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(crop_row, text="Allow upscaling",
                        variable=self.extract_upscale_var).pack(side="left")

        # --- AI upscale on demand ---
        ai_row = ctk.CTkFrame(self.extract_frame)
        ai_row.pack(fill="x", padx=15, pady=5)
        self.extract_ai_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(ai_row, text="🔍 AI upscale when needed:",
                        variable=self.extract_ai_var).pack(side="left", padx=(0, 10))
        self.extract_ai_preset_var = ctk.StringVar(value=DEFAULT_UPSCALE_PRESET)
        ctk.CTkOptionMenu(ai_row, variable=self.extract_ai_preset_var,
                          values=list(UPSCALE_PRESETS.keys()),
                          width=190).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(ai_row,
                     text="only crops whose source is too small for the framing",
                     text_color="#888", font=ctk.CTkFont(size=10)).pack(side="left")

        # --- PDF handling ---
        pdf_row = ctk.CTkFrame(self.extract_frame)
        pdf_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(pdf_row, text="PDF pages:").pack(side="left")
        self.extract_pdf_mode_var = ctk.StringVar(
            value=list(PDF_MODES.keys())[0])
        ctk.CTkOptionMenu(pdf_row, variable=self.extract_pdf_mode_var,
                          values=list(PDF_MODES.keys()),
                          width=280).pack(side="left", padx=(5, 10))
        ctk.CTkLabel(pdf_row,
                     text="scanned pages are often stored as split strips",
                     text_color="#888", font=ctk.CTkFont(size=10)).pack(side="left")

        # --- Custom size row (shown only for "Custom...") ---
        self.extract_custom_row = ctk.CTkFrame(self.extract_frame)
        # Not packed until preset = Custom...
        ctk.CTkLabel(self.extract_custom_row, text="Custom W:").pack(side="left")
        self.extract_custom_w = ctk.CTkEntry(self.extract_custom_row, width=70, placeholder_text="px")
        self.extract_custom_w.pack(side="left", padx=(5, 15))
        ctk.CTkLabel(self.extract_custom_row, text="Custom H:").pack(side="left")
        self.extract_custom_h = ctk.CTkEntry(self.extract_custom_row, width=70, placeholder_text="px")
        self.extract_custom_h.pack(side="left", padx=5)

        # --- Chain-to-sort option ---
        chain_row = ctk.CTkFrame(self.extract_frame)
        chain_row.pack(fill="x", padx=15, pady=5)

        self.extract_chain_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(chain_row, text="Chain to sort after extraction:",
                        variable=self.extract_chain_var).pack(side="left", padx=(0, 10))

        self.extract_chain_mode_var = ctk.StringVar(value="Sort by Checkpoint")
        self.extract_chain_menu = ctk.CTkOptionMenu(
            chain_row,
            variable=self.extract_chain_mode_var,
            values=["Sort by Checkpoint", "Sort by Color", "Flatten Images"],
            width=180,
        )
        self.extract_chain_menu.pack(side="left")

        # --- Info ---
        ctk.CTkLabel(
            self.extract_frame,
            text="📦 Extracts images from PDF/EPUB/MOBI and CBZ/CBR/CB7/CBT/ZIP/RAR/7Z/TAR archives.\n"
                 "Face crop uses a YOLO face model (ultralytics) and never upscales past native resolution.",
            text_color="#aaa", font=ctk.CTkFont(size=11), justify="left",
        ).pack(padx=15, pady=(5, 15))

        # Internal state
        self._extract_input_paths = []

    def _on_crop_preset_change(self, value):
        if value == "Custom...":
            self.extract_custom_row.pack(fill="x", padx=15, pady=(0, 5))
        else:
            self.extract_custom_row.pack_forget()

    def extract_images(self):
        """Run image extraction, then optionally chain to a sort operation."""
        if not self._extract_input_paths:
            messagebox.showerror("Error", "Please select source file(s) or directory.")
            return

        output_dir = self.output_dir if self.output_dir else "extracted_images"

        try:
            min_w = int(self.extract_min_w.get().strip() or 512)
            min_h = int(self.extract_min_h.get().strip() or 512)
        except ValueError:
            min_w = min_h = 512

        preset_label = self.extract_crop_var.get()
        crop_size = CROP_PRESETS.get(preset_label)
        if crop_size == "custom":
            try:
                crop_size = (int(self.extract_custom_w.get()), int(self.extract_custom_h.get()))
            except ValueError:
                messagebox.showerror("Error", "Invalid custom crop dimensions.")
                return

        crop_mode = self.extract_crop_mode_var.get() if crop_size else "none"
        face_zoom = FACE_FRAMING_PRESETS.get(self.extract_framing_var.get(), 2.2)
        pdf_mode = PDF_MODES.get(self.extract_pdf_mode_var.get(), "stitch")
        max_upscale = 4.0 if self.extract_upscale_var.get() else 1.0
        folder_prefix = self.extract_prefix_entry.get().strip()
        chain = self.extract_chain_var.get()
        chain_mode = self.extract_chain_mode_var.get()

        upscaler = None
        if self.extract_ai_var.get() and crop_size:
            model = resolve_preset(self.extract_ai_preset_var.get(),
                                   self.upscale_models_entry.get().strip()
                                   or DEFAULT_UPSCALE_MODELS_DIR)
            if model is None:
                messagebox.showerror(
                    "Error", "AI upscale is on, but no upscale models were found.\n"
                             "Check the models folder in the AI Upscale tab.")
                return
            upscaler = Upscaler(model, log=self.logger.log_info)

        self.log_message(f"📦 Starting extraction → {output_dir}  crop={preset_label}  "
                         f"mode={crop_mode}  pdf={pdf_mode}"
                         + (f"  ai={upscaler.name}" if upscaler else ""))

        progress_window = ProgressWindow(self, "Extracting Images", output_dir)

        def run_extract():
            try:
                extractor = ImageExtractorSorter(
                    logger=self.logger,
                    min_width=min_w,
                    min_height=min_h,
                    output_dir=output_dir,
                    folder_prefix=folder_prefix,
                    crop_size=crop_size,
                    crop_mode=crop_mode,
                    face_zoom=face_zoom,
                    pdf_mode=pdf_mode,
                    max_upscale=max_upscale,
                    upscaler=upscaler,
                )

                def on_progress(completed, total, filename):
                    progress_window.enqueue(("progress", (completed, total, filename)))
                    if filename:
                        progress_window.enqueue(("log", f"Processing: {filename}"))

                try:
                    results = extractor.process_paths(
                        self._extract_input_paths,
                        progress_callback=on_progress,
                    )
                finally:
                    if upscaler is not None:
                        upscaler.close()

                progress_window.enqueue(("log", f"✅ Extracted {results['total_extracted']} images from {results['total_files']} file(s)"))
                if results.get('ai_upscaled'):
                    progress_window.enqueue(("log", f"🔍 AI-upscaled {results['ai_upscaled']} "
                                                    f"crop(s) that were too small for the framing"))
                if results.get('framing_clamped'):
                    progress_window.enqueue(("log", f"⚠️ {results['framing_clamped']}/"
                                                    f"{results['face_crops']} face crops framed "
                                                    f"wider than requested — see _extraction_info.txt"))
                progress_window.enqueue(("complete", True))

                # Chain to sort if requested
                if chain and results["total_extracted"] > 0:
                    self.source_dir = results["output_dir"]
                    self.after(500, lambda: self._run_chained_sort(chain_mode, results["output_dir"]))

            except Exception as e:
                progress_window.enqueue(("error", str(e)))
                self.logger.log_error(f"Extraction failed: {e}", str(self._extract_input_paths), "Extraction")

        Thread(target=run_extract, daemon=True).start()

    def _run_chained_sort(self, chain_mode: str, source_dir: str):
        """Switch to the selected sort mode pre-filled with extracted output."""
        self.source_dir = source_dir
        self.mode_var.set(chain_mode)
        self._switch_mode(chain_mode)
        self.log_message(f"🔗 Chained to '{chain_mode}' — source set to extracted folder.")

    def _build_manual_form(self):
        """Build the Manual Sort (Triage) form."""
        # Source directory
        src_row = ctk.CTkFrame(self.manual_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Image Folder",
                      command=lambda: self._choose_directory("source")).pack(side="left")
        self.manual_src_label = ctk.CTkLabel(src_row, text="No folder selected", text_color="#888")
        self.manual_src_label.pack(side="left", padx=(10, 0))

        # Bucket names
        buckets_row = ctk.CTkFrame(self.manual_frame)
        buckets_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(buckets_row, text="Bucket names:").pack(side="left")

        self.manual_bucket_entries = []
        defaults = ["Keep", "Favorites", "Maybe"]
        for i in range(3):
            e = ctk.CTkEntry(buckets_row, width=110, placeholder_text=f"Bucket {i+1}")
            e.insert(0, defaults[i])
            e.pack(side="left", padx=5)
            self.manual_bucket_entries.append(e)

        ctk.CTkLabel(buckets_row, text=f"+ {TRASH_BUCKET} (always)",
                     text_color="#F44336").pack(side="left", padx=(10, 0))

        self.manual_out_entry = self._output_row(self.manual_frame,
                                                 "bucket folders go inside the image folder")

        # Info
        ctk.CTkLabel(
            self.manual_frame,
            text="🖼️ Visual triage: browse a gallery, view full-size, press 1-4 to bucket each image,\n"
                 "then Execute to move them into labeled subfolders. Unassigned images stay in place.",
            text_color="#aaa", font=ctk.CTkFont(size=11), justify="left",
        ).pack(padx=15, pady=(5, 15))

    def _output_row(self, parent, blank_means: str):
        """An optional output-folder field with a Browse button; returns the entry."""
        row = ctk.CTkFrame(parent)
        row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(row, text="Output folder:").pack(side="left")
        entry = ctk.CTkEntry(row, width=380, placeholder_text=f"(blank = {blank_means})")
        entry.pack(side="left", padx=5)

        def browse():
            chosen = filedialog.askdirectory(title="Choose output folder")
            if chosen:
                entry.delete(0, "end")
                entry.insert(0, chosen)

        ctk.CTkButton(row, text="Browse", width=70, command=browse).pack(side="left")
        ctk.CTkButton(row, text="Clear", width=50, fg_color="#555",
                      command=lambda: entry.delete(0, "end")).pack(side="left", padx=5)
        return entry

    @staticmethod
    def _output_root(entry):
        text = entry.get().strip() if entry is not None else ""
        return Path(text) if text else None

    def manual_sort(self):
        """Open the triage window for the selected folder."""
        if not self.source_dir or not os.path.isdir(self.source_dir):
            messagebox.showerror("Error", "Please select an image folder first.")
            return

        bucket_names = [e.get().strip() for e in self.manual_bucket_entries if e.get().strip()]
        if not bucket_names:
            bucket_names = ["Keep"]

        sorter = ManualSorter(self.logger, self.source_dir, bucket_names)
        sorter.dest_root = self._output_root(self.manual_out_entry)

        if not sorter.images:
            messagebox.showerror("Error", "No images found in the selected folder.\n"
                                 f"Supported: {', '.join(sorted(IMAGE_EXTENSIONS))}")
            return

        self.log_message(f"🖼️ Opening triage: {len(sorter.images)} images, buckets: {', '.join(sorter.buckets)}")
        TriageWindow(self, sorter, self.log_message, crop_defaults=self._crop_defaults())

    def _build_crop_form(self):
        """Build the Manual Crop form (its settings also apply to C in Triage)."""
        f = self.crop_frame

        src_row = ctk.CTkFrame(f)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Image Folder",
                      command=lambda: self._choose_directory("source")).pack(side="left")
        self.crop_src_label = ctk.CTkLabel(src_row, text="No folder selected", text_color="#888")
        self.crop_src_label.pack(side="left", padx=(10, 0))

        preset_row = ctk.CTkFrame(f)
        preset_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(preset_row, text="Size:").pack(side="left")
        self.crop_preset_var = ctk.StringVar(value=DEFAULT_CROP_PRESET)
        ctk.CTkOptionMenu(preset_row, variable=self.crop_preset_var, width=260,
                          values=[k for k, v in CROP_SIZE_PRESETS.items() if isinstance(v, tuple)]
                          ).pack(side="left", padx=(5, 0))

        ai_row = ctk.CTkFrame(f)
        ai_row.pack(fill="x", padx=15, pady=5)
        self.crop_ai_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(ai_row, text="AI upscale when needed",
                        variable=self.crop_ai_var).pack(side="left")
        ctk.CTkLabel(ai_row, text="Model:").pack(side="left", padx=(15, 0))
        self._crop_models = {p.stem: p for p in list_upscale_models(DEFAULT_UPSCALE_MODELS_DIR)}
        default_model = resolve_preset(DEFAULT_UPSCALE_PRESET, DEFAULT_UPSCALE_MODELS_DIR)
        names = list(self._crop_models) or ["(no models found)"]
        self.crop_model_var = ctk.StringVar(
            value=default_model.stem if default_model else names[0])
        ctk.CTkOptionMenu(ai_row, variable=self.crop_model_var, values=names,
                          width=220).pack(side="left", padx=(5, 0))

        self.crop_out_entry = self._output_row(f, "cropped__<size>/ next to each image")

        ctk.CTkLabel(
            f,
            text="✂ Frame stays fixed — drag the image under it, scroll to zoom. "
                 "Enter saves a copy to cropped__<size>/ and moves on.\n"
                 "☆ or S stars a size: starred sizes head the list and Tab cycles them.\n"
                 "These settings also apply when you press C in Manual Sort (Triage).",
            text_color="#aaa", font=ctk.CTkFont(size=11), justify="left",
        ).pack(padx=15, pady=(5, 15))

    def _crop_defaults(self) -> dict:
        # The editor lists models from the AI Upscale tab's folder
        entry = getattr(self, "upscale_models_entry", None)
        models_dir = (entry.get().strip() if entry is not None else "") or DEFAULT_UPSCALE_MODELS_DIR
        name = self.crop_model_var.get()
        in_folder = {p.stem: p for p in list_upscale_models(models_dir)}
        return {"preset": self.crop_preset_var.get(),
                "ai": bool(self.crop_ai_var.get()),
                "model": in_folder.get(name) or self._crop_models.get(name),
                "models_dir": models_dir,
                "output_root": self._output_root(getattr(self, "crop_out_entry", None)),
                "favorites_path": CROP_FAVORITES_PATH}

    # ------------------------------------------------------------------ Find Duplicates

    def _dup_load_settings(self) -> dict:
        try:
            data = json.loads(Path(DUP_SETTINGS_PATH).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        folders = [str(f) for f in data.get("folders", []) if isinstance(f, str)]
        strictness = data.get("strictness")
        return {"folders": folders,
                "strictness": strictness if strictness in STRICTNESS else "Normal"}

    def _dup_save_settings(self) -> None:
        try:
            Path(DUP_SETTINGS_PATH).write_text(json.dumps(
                {"folders": self.dup_folders, "strictness": self.dup_strictness_var.get()},
                indent=2), encoding="utf-8")
        except OSError as e:
            self.log_message(f"⚠ Couldn't save duplicate finder settings: {e}")

    def _build_dup_form(self):
        """Build the Find Duplicates form."""
        f = self.dup_frame
        settings = self._dup_load_settings()
        self.dup_folders = settings["folders"]

        row = ctk.CTkFrame(f)
        row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkLabel(row, text="Folders to scan:").pack(side="left")
        ctk.CTkButton(row, text="➕ Add folder", width=110,
                      command=self._dup_add_folder).pack(side="left", padx=(10, 4))
        ctk.CTkButton(row, text="➖ Remove selected", width=140, fg_color="#555",
                      command=self._dup_remove_folder).pack(side="left", padx=4)

        self.dup_listbox = tk.Listbox(f, height=4, selectmode="extended", bg="#2b2b2b",
                                      fg="#dddddd", selectbackground="#1f6aa5",
                                      highlightthickness=0, borderwidth=0)
        self.dup_listbox.pack(fill="x", padx=15, pady=5)

        strict_row = ctk.CTkFrame(f)
        strict_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(strict_row, text="Look-alike strictness:").pack(side="left")
        self.dup_strictness_var = ctk.StringVar(value=settings["strictness"])
        ctk.CTkSegmentedButton(strict_row, values=list(STRICTNESS),
                               variable=self.dup_strictness_var,
                               command=lambda _v: self._dup_save_settings()
                               ).pack(side="left", padx=(10, 0))

        trash_row = ctk.CTkFrame(f)
        trash_row.pack(fill="x", padx=15, pady=5)
        self.dup_trash_label = ctk.CTkLabel(trash_row, text="")
        self.dup_trash_label.pack(side="left")
        ctk.CTkButton(trash_row, text="Empty", width=80, fg_color="#B71C1C",
                      hover_color="#7F0000", command=self._dup_empty_trash).pack(side="right", padx=4)
        ctk.CTkButton(trash_row, text="Restore all", width=100,
                      command=self._dup_restore_all).pack(side="right", padx=4)

        ctk.CTkLabel(
            f,
            text="🔍 Finds identical copies and look-alikes (e.g. a post_sampler image and its 4x upscale)\n"
                 "across all listed folders and keeps the highest-resolution copy. Extras go to\n"
                 "_duplicates_trash inside each folder; nothing is deleted until you press Empty.",
            text_color="#aaa", font=ctk.CTkFont(size=11), justify="left",
        ).pack(padx=15, pady=(5, 15))

        self._dup_refresh_list()
        self._dup_refresh_trash()

    def _dup_refresh_list(self) -> None:
        self.dup_listbox.delete(0, "end")
        for folder in self.dup_folders:
            self.dup_listbox.insert("end", folder)

    def _dup_refresh_trash(self) -> None:
        try:
            files, size = trash_summary(self.dup_folders)
        except OSError as e:
            self.dup_trash_label.configure(text="🗑 Duplicates trash: couldn't read the trash log")
            self.log_message(f"⚠ Duplicates trash: {e}")
            return
        self.dup_trash_label.configure(
            text=f"🗑 Duplicates trash: {files} files · {size / 1e9:.1f} GB")

    def _dup_should_cancel(self, progress_window) -> bool:
        return bool(getattr(progress_window, "cancelled", False) or self._app_closing)

    def _on_app_close(self) -> None:
        """Closing Sorter stops a running duplicate scan instead of leaving its
        worker processes running hidden until the scan would have finished. A sort
        that is writing finishes its current file first: no cut-off pictures."""
        self._app_closing = True
        writing = [w for w in self.winfo_children() if isinstance(w, TagPreviewWindow) and w.busy()]
        if writing:
            for window in writing:
                window.stop()
            self.after(200, self._on_app_close)
            return
        self.destroy()

    def _dup_add_folder(self) -> None:
        start = self.dup_folders[-1] if self.dup_folders else r"D:\ComfyUI_windows_portable\ComfyUI\output"
        directory = filedialog.askdirectory(title="Add a folder to scan for duplicates",
                                            initialdir=start)
        if not directory:
            return
        folder = str(Path(directory).resolve())
        if folder not in self.dup_folders:
            self.dup_folders.append(folder)
            self._dup_save_settings()
            self._dup_refresh_list()
            self._dup_refresh_trash()

    def _dup_remove_folder(self) -> None:
        for i in sorted(self.dup_listbox.curselection(), reverse=True):
            del self.dup_folders[i]
        self._dup_save_settings()
        self._dup_refresh_list()
        self._dup_refresh_trash()

    def _dup_restore_all(self) -> None:
        files, size = trash_summary(self.dup_folders)
        if not files:
            messagebox.showinfo("Duplicates trash", "The duplicates trash is empty.")
            return
        if not messagebox.askyesno("Restore all",
                                   f"Put {files} files ({size / 1e9:.1f} GB) back where they came from?"):
            return
        result = restore_all(self.dup_folders)
        self.log_message(f"↩ Restored {len(result.moved)} files from the duplicates trash")
        for path, reason in result.skipped:
            self.log_message(f"  ⚠ {Path(path).name}: {reason}")
        self._dup_refresh_trash()

    def _dup_empty_trash(self) -> None:
        files, size = trash_summary(self.dup_folders)
        if not files:
            messagebox.showinfo("Duplicates trash", "The duplicates trash is empty.")
            return
        if not messagebox.askyesno(
                "Empty duplicates trash",
                f"Permanently delete {files} files ({size / 1e9:.1f} GB) from the duplicates trash?\n\n"
                "This can't be undone."):
            return
        result = empty_trash(self.dup_folders)
        self.log_message(f"🗑 Emptied the duplicates trash: {len(result.moved)} files, "
                         f"{result.bytes / 1e9:.2f} GB freed")
        for path, reason in result.skipped:
            self.log_message(f"  ⚠ {Path(path).name}: {reason}")
        self._dup_refresh_trash()

    def find_duplicates(self):
        """Index the listed folders, group duplicates, open the review window."""
        if not self.dup_folders:
            messagebox.showerror("Error", "Add at least one folder to scan.")
            return
        try:
            index = ImageIndex(DUP_INDEX_PATH)
        except IndexCorrupt:
            if not messagebox.askyesno(
                    "Damaged index",
                    "The duplicate index is damaged. Move it aside and build a new one?"):
                return
            rebuild_index(DUP_INDEX_PATH)
            index = ImageIndex(DUP_INDEX_PATH)

        folders = list(self.dup_folders)
        strictness = self.dup_strictness_var.get()
        progress_window = ProgressWindow(self, "Finding Duplicates")

        started = []

        def scan_progress(done, total, name):
            if not started:
                started.append(time.monotonic())
            eta = eta_text(done, total, time.monotonic() - started[0])
            progress_window.enqueue(("progress", (done, total, f"{eta} · {name}" if eta else name)))

        def run():
            try:
                progress_window.enqueue(("operation", "Indexing images…"))
                stats = index.scan(
                    folders,
                    progress=scan_progress,
                    cancel=lambda: self._dup_should_cancel(progress_window))
                for missing in stats.missing_folders:
                    progress_window.enqueue(("log", f"⚠ Folder not found: {missing}"))
                summary = (f"🔍 Indexed {stats.found} images ({stats.hashed} read, "
                           f"{stats.cached} from cache, {stats.errors} unreadable)")
                progress_window.enqueue(("log", summary))
                self.after(0, self.log_message, summary)
                if stats.cancelled:
                    progress_window.enqueue(("complete", False))
                    return
                progress_window.enqueue(("operation", "Grouping duplicates…"))
                certain, probable = find_sets(index.rows(folders), strictness,
                                              index.not_duplicate_pairs())
                progress_window.enqueue(("complete", True))
                self.after(0, self._dup_open_results, progress_window, index, certain, probable)
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
                self.logger.log_error(f"Find duplicates failed: {e}", folders[0], "Find Duplicates")

        Thread(target=run, daemon=True).start()

    def _dup_open_results(self, progress_window, index, certain, probable) -> None:
        try:
            progress_window.destroy()
        except Exception:
            pass
        if not certain and not probable:
            messagebox.showinfo("Find Duplicates", "No duplicates found.")
            return
        window = DuplicatesWindow(self, index, certain, probable, self.log_message)
        window.bind("<Destroy>", lambda e: e.widget is window and self._dup_refresh_trash())

    # ------------------------------------------------------------------ Dataset Builder

    def _dataset_load_settings(self) -> dict:
        try:
            data = json.loads(Path(DATASET_SETTINGS_PATH).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}

        def text(key, default=""):
            value = data.get(key)
            return value if isinstance(value, str) else default

        threshold = data.get("wd_threshold")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) \
                or not 0 < threshold <= 1:
            threshold = 0.35
        folders = data.get("folders")
        caption_format = text("caption_format")
        tagger = text("tagger")
        return {"folders": [f for f in folders if isinstance(f, str)] if isinstance(folders, list) else [],
                "output_root": text("output_root"),
                "name": text("name"),
                "trigger": text("trigger"),
                "caption_format": caption_format if caption_format in CAPTION_FORMATS else "tags+sentence",
                "tagger": tagger if tagger in DATASET_TAGGERS.values() else "promptgen",
                "wd_threshold": float(threshold),
                "promptgen_dir": text("promptgen_dir", PROMPTGEN_DEFAULT_DIR) or PROMPTGEN_DEFAULT_DIR}

    def _dataset_threshold(self):
        """The WD threshold typed in the form, None when it isn't a number in (0, 1]."""
        try:
            value = float(self.dataset_threshold_entry.get().strip())
        except ValueError:
            return None
        return value if 0 < value <= 1 else None

    def _dataset_settings(self) -> DatasetSettings:
        """What the form currently says (the name is not validated here)."""
        threshold = self._dataset_threshold()
        return DatasetSettings(
            name=self.dataset_name_entry.get().strip(),
            output_root=self.dataset_root_entry.get().strip(),
            trigger=self.dataset_trigger_entry.get().strip(),
            caption_format=DATASET_FORMATS.get(self.dataset_format_var.get(), "tags+sentence"),
            tagger=DATASET_TAGGERS.get(self.dataset_tagger_var.get(), "promptgen"),
            wd_threshold=threshold if threshold is not None else 0.35,
            promptgen_dir=self.dataset_promptgen_entry.get().strip() or PROMPTGEN_DEFAULT_DIR)

    def _dataset_save_settings(self, *_ignored) -> None:
        s = self._dataset_settings()
        try:
            Path(DATASET_SETTINGS_PATH).write_text(json.dumps(
                {"folders": self.dataset_folders, "output_root": s.output_root, "name": s.name,
                 "trigger": s.trigger, "caption_format": s.caption_format, "tagger": s.tagger,
                 "wd_threshold": s.wd_threshold, "promptgen_dir": s.promptgen_dir},
                indent=2), encoding="utf-8")
        except OSError as e:
            self.log_message(f"⚠ Couldn't save dataset builder settings: {e}")

    def _build_dataset_form(self):
        """Build the Dataset Builder form."""
        f = self.dataset_frame
        saved = self._dataset_load_settings()
        self.dataset_folders = saved["folders"]
        self._dataset_factory = dataset_default_factory

        def entry_row(label, value, width=380, placeholder=""):
            row = ctk.CTkFrame(f)
            row.pack(fill="x", padx=15, pady=5)
            ctk.CTkLabel(row, text=label, width=130, anchor="w").pack(side="left")
            entry = ctk.CTkEntry(row, width=width, placeholder_text=placeholder)
            entry.pack(side="left", padx=(10, 0))
            if value:
                entry.insert(0, value)
            entry.bind("<FocusOut>", self._dataset_save_settings)
            return row, entry

        row = ctk.CTkFrame(f)
        row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkLabel(row, text="Folders to build from:").pack(side="left")
        ctk.CTkButton(row, text="➕ Add folder", width=110,
                      command=self._dataset_add_folder).pack(side="left", padx=(10, 4))
        ctk.CTkButton(row, text="➖ Remove selected", width=140, fg_color="#555",
                      command=self._dataset_remove_folder).pack(side="left", padx=4)
        self.dataset_listbox = tk.Listbox(f, height=4, selectmode="extended", bg="#2b2b2b",
                                          fg="#dddddd", selectbackground="#1f6aa5",
                                          highlightthickness=0, borderwidth=0)
        self.dataset_listbox.pack(fill="x", padx=15, pady=5)

        row, self.dataset_root_entry = entry_row("Output folder:", saved["output_root"],
                                                 placeholder="datasets are made inside this folder")
        ctk.CTkButton(row, text="Browse…", width=80,
                      command=self._dataset_browse_root).pack(side="left", padx=10)
        _, self.dataset_name_entry = entry_row("Dataset name:", saved["name"], width=220,
                                               placeholder="e.g. mychar")
        _, self.dataset_trigger_entry = entry_row("Trigger word:", saved["trigger"], width=220,
                                                  placeholder="optional, e.g. zxc woman")

        fmt_row = ctk.CTkFrame(f)
        fmt_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(fmt_row, text="Caption format:", width=130, anchor="w").pack(side="left")
        format_label = next(k for k, v in DATASET_FORMATS.items() if v == saved["caption_format"])
        self.dataset_format_var = ctk.StringVar(value=format_label)
        ctk.CTkSegmentedButton(fmt_row, values=list(DATASET_FORMATS), variable=self.dataset_format_var,
                               command=self._dataset_save_settings).pack(side="left", padx=(10, 0))

        self.dataset_tagger_row = ctk.CTkFrame(f)
        self.dataset_tagger_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(self.dataset_tagger_row, text="Tagger:", width=130, anchor="w").pack(side="left")
        tagger_label = next(k for k, v in DATASET_TAGGERS.items() if v == saved["tagger"])
        self.dataset_tagger_var = ctk.StringVar(value=tagger_label)
        ctk.CTkOptionMenu(self.dataset_tagger_row, variable=self.dataset_tagger_var,
                          values=list(DATASET_TAGGERS), width=220,
                          command=self._dataset_tagger_changed).pack(side="left", padx=(10, 0))

        self.dataset_threshold_row, self.dataset_threshold_entry = entry_row(
            "WD threshold:", f"{saved['wd_threshold']:g}", width=70)
        self.dataset_threshold_row.pack_forget()

        row, self.dataset_promptgen_entry = entry_row("PromptGen folder:", saved["promptgen_dir"])
        ctk.CTkButton(row, text="Browse…", width=80,
                      command=self._dataset_browse_promptgen).pack(side="left", padx=10)

        ctk.CTkButton(f, text="📚 Build…", width=140, command=self._dataset_build
                      ).pack(anchor="w", padx=15, pady=(10, 5))
        ctk.CTkLabel(
            f,
            text="📚 Pick a few folders of images; Sorter finds duplicates, lets you crop and caption\n"
                 "them, and writes a training-ready folder (images + .txt captions) you can re-open later.",
            text_color="#aaa", font=ctk.CTkFont(size=11), justify="left",
        ).pack(padx=15, pady=(5, 15), anchor="w")

        self._dataset_refresh_list()
        self._dataset_tagger_changed()

    def _dataset_tagger_changed(self, *_ignored) -> None:
        """The WD threshold only means something for the WD tagger."""
        if DATASET_TAGGERS.get(self.dataset_tagger_var.get()) == "wd":
            if not self.dataset_threshold_row.winfo_manager():
                self.dataset_threshold_row.pack(fill="x", padx=15, pady=5,
                                                after=self.dataset_tagger_row)
        else:
            self.dataset_threshold_row.pack_forget()
        self._dataset_save_settings()

    def _dataset_refresh_list(self) -> None:
        self.dataset_listbox.delete(0, "end")
        for folder in self.dataset_folders:
            self.dataset_listbox.insert("end", folder)

    def _dataset_add_folder(self) -> None:
        start = self.dataset_folders[-1] if self.dataset_folders else r"D:\ComfyUI_windows_portable\ComfyUI\output"
        directory = filedialog.askdirectory(title="Add a folder of images", initialdir=start)
        if not directory:
            return
        folder = str(Path(directory).resolve())
        if folder not in self.dataset_folders:
            self.dataset_folders.append(folder)
            self._dataset_save_settings()
            self._dataset_refresh_list()

    def _dataset_remove_folder(self) -> None:
        for i in sorted(self.dataset_listbox.curselection(), reverse=True):
            del self.dataset_folders[i]
        self._dataset_save_settings()
        self._dataset_refresh_list()

    def _dataset_browse(self, entry, title) -> None:
        directory = filedialog.askdirectory(title=title, initialdir=entry.get().strip() or None)
        if directory:
            entry.delete(0, "end")
            entry.insert(0, str(Path(directory).resolve()))
            self._dataset_save_settings()

    def _dataset_browse_root(self) -> None:
        self._dataset_browse(self.dataset_root_entry, "Folder to make the dataset in")

    def _dataset_browse_promptgen(self) -> None:
        self._dataset_browse(self.dataset_promptgen_entry, "Florence-2 PromptGen model folder")

    def _dataset_build(self) -> None:
        """Validate the form, settle the tagger and GPU questions, then index and open the window."""
        settings = self._dataset_settings()
        title = "Dataset Builder"
        name = safe_dataset_name(settings.name)
        if name is None:
            messagebox.showerror(title, "That dataset name can't be used as a folder name. Use letters, "
                                        "numbers, spaces, dashes or underscores (no \\ / : * ? \" < > |).")
            return
        settings.name = name
        if not self.dataset_folders:
            messagebox.showerror(title, "Add at least one folder of images to build from.")
            return
        if not settings.output_root or not os.path.isdir(settings.output_root):
            messagebox.showerror(title, "Choose an output folder that exists; the dataset folder is "
                                        "made inside it.")
            return
        if not os.path.isdir(settings.promptgen_dir):
            messagebox.showerror(title, f"The PromptGen model folder wasn't found:\n{settings.promptgen_dir}\n\n"
                                        "Browse to your Florence-2 PromptGen folder.")
            return
        if settings.tagger == "wd" and self._dataset_threshold() is None:
            messagebox.showerror(title, "The WD threshold must be a number above 0 and up to 1 (e.g. 0.35).")
            return
        self._dataset_save_settings()
        folders = list(self.dataset_folders)

        def without_wd(error) -> None:
            if error is not None:
                messagebox.showerror("Dataset Builder",
                                     f"Couldn't download the WD tagger: {error}\n\n"
                                     "Using PromptGen tags for this run.")
            # PromptGen tags for this run only; the saved choice stays
            self._dataset_check_gpu(replace(settings, tagger="promptgen"), folders)

        if settings.tagger == "wd":
            self._ensure_wd(title, lambda: self._dataset_check_gpu(settings, folders), without_wd)
        else:
            self._dataset_check_gpu(settings, folders)

    # ------------------------------------------------------------------ WD tagger and GPU questions

    @staticmethod
    def _close_progress(progress_window) -> None:
        try:
            progress_window.destroy()
        except Exception:
            pass

    def _ensure_wd(self, title, on_ready, on_unavailable) -> None:
        """Call on_ready() once the WD tagger is on disk, asking before downloading it.
        on_unavailable(error) when it can't be had; error is None when the user said no."""
        if wd_present():
            on_ready()
            return
        progress_window = ProgressWindow(self, "Checking the WD tagger")
        progress_window.enqueue(("operation", "Checking download size…"))

        def run():
            # Look the download size up on a worker: it's a network call
            try:
                size = f" ({wd_download_size() / 1e9:.1f} GB)"
            except Exception:
                size = ""
            self.after(0, ask, size)

        def ask(size):
            self._close_progress(progress_window)
            if messagebox.askyesno(title, f"Download the WD tagger{size} from Hugging Face?"):
                self._download_wd(on_ready, on_unavailable)
            else:
                on_unavailable(None)

        Thread(target=run, daemon=True).start()

    def _download_wd(self, on_ready, on_unavailable) -> None:
        progress_window = ProgressWindow(self, "Downloading the WD tagger")

        def run():
            error = None
            try:
                download_wd(progress=lambda name: progress_window.enqueue(
                    ("operation", f"Downloading {name}…")))
            except Exception as e:
                error = e
            self.after(0, finished, error)

        def finished(error):
            self._close_progress(progress_window)
            if error is None:
                on_ready()
            else:
                on_unavailable(error)

        Thread(target=run, daemon=True).start()

    @staticmethod
    def _gpu_ok(title, doing) -> bool:
        """Ask before running a model on the CPU or with little graphics memory free."""
        free = free_vram_gb()
        if free is None:
            question = f"No NVIDIA GPU found — {doing} will run on the CPU and be slow. Continue?"
        elif free < MIN_FREE_VRAM_GB:
            question = (f"Only {free:.1f} GB of graphics memory is free "
                        "(ComfyUI may be running). Continue anyway?")
        else:
            return True
        return bool(messagebox.askyesno(title, question))

    def _open_index(self):
        """The image index, or None when it is damaged and the user keeps it."""
        try:
            return ImageIndex(DUP_INDEX_PATH)
        except IndexCorrupt:
            if not messagebox.askyesno(
                    "Damaged index",
                    "The image index is damaged. Move it aside and build a new one?"):
                return None
            rebuild_index(DUP_INDEX_PATH)
            return ImageIndex(DUP_INDEX_PATH)

    # ------------------------------------------------------------------ Dataset Builder run

    def _dataset_check_gpu(self, settings, folders) -> None:
        if self._gpu_ok("Dataset Builder", "captioning"):
            self._dataset_start(settings, folders)

    def _dataset_start(self, settings, folders) -> None:
        index = self._open_index()
        if index is None:
            return

        progress_window = ProgressWindow(self, "Building Dataset")
        started = []

        def scan_progress(done, total, name):
            if not started:
                started.append(time.monotonic())
            eta = eta_text(done, total, time.monotonic() - started[0])
            progress_window.enqueue(("progress", (done, total, f"{eta} · {name}" if eta else name)))

        def run():
            try:
                progress_window.enqueue(("operation", "Indexing images…"))
                stats = index.scan(
                    folders,
                    progress=scan_progress,
                    cancel=lambda: self._dup_should_cancel(progress_window))
                for missing in stats.missing_folders:
                    progress_window.enqueue(("log", f"⚠ Folder not found: {missing}"))
                summary = (f"📚 Indexed {stats.found} images ({stats.hashed} read, "
                           f"{stats.cached} from cache, {stats.errors} unreadable)")
                progress_window.enqueue(("log", summary))
                self.after(0, self.log_message, summary)
                if stats.cancelled:
                    progress_window.enqueue(("complete", False))
                    return
                progress_window.enqueue(("operation", "Grouping duplicates…"))
                dataset_dir = Path(settings.output_root) / settings.name
                # the dataset's own copies (output folder inside a source folder) aren't sources
                rows = [r for r in index.rows(folders) if not is_inside(r.path, dataset_dir)]
                errors = [e for e in index.error_rows(folders) if not is_inside(e[0], dataset_dir)]
                certain, probable = find_sets(rows, "Normal", index.not_duplicate_pairs())
                items = build_items(rows, certain, probable, errors)
                manifest = load_manifest(dataset_dir) if (dataset_dir / MANIFEST_NAME).is_file() else None
                if manifest is not None:
                    try:
                        apply_manifest(items, manifest, dataset_dir)
                    except Exception as e:
                        self.after(0, self.log_message,
                                   f"⚠ Couldn't restore the saved choices for {settings.name}: {e}")
                progress_window.enqueue(("complete", True))
                self.after(0, self._dataset_open_window, progress_window, index, items, settings)
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
                self.logger.log_error(f"Dataset build failed: {e}", folders[0], "Dataset Builder")

        Thread(target=run, daemon=True).start()

    def _dataset_open_window(self, progress_window, index, items, settings) -> None:
        try:
            progress_window.destroy()
        except Exception:
            pass
        if not items:
            messagebox.showinfo("Dataset Builder", "No images found in those folders.")
            return
        DatasetWindow(self, index, items, settings, self.log_message,
                      captioner_factory=self._dataset_factory, sorter_dir=Path(current_dir))

    def manual_crop(self):
        """Open the crop-only triage window for the selected folder."""
        if not self.source_dir or not os.path.isdir(self.source_dir):
            messagebox.showerror("Error", "Please select an image folder first.")
            return
        sorter = ManualSorter(self.logger, self.source_dir, ["Keep"])
        if not sorter.images:
            messagebox.showerror("Error", "No images found in the selected folder.\n"
                                 f"Supported: {', '.join(sorted(IMAGE_EXTENSIONS))}")
            return
        self.log_message(f"✂️ Opening manual crop: {len(sorter.images)} images, "
                         f"size {self.crop_preset_var.get()}")
        TriageWindow(self, sorter, self.log_message, crop_only=True,
                     crop_defaults=self._crop_defaults())

    def _chain_civitai_prep(self, output_dir, progress_window):
        """Run Civitai Prep in-place over a sorted output tree.

        Called from sort worker threads when the mode's Civitai Prep
        checkbox is on. Recursive + in-place, so the sorted folder
        structure is preserved and no duplicate copies are made.
        """
        try:
            models_dir = self.civitai_models_entry.get().strip() or \
                r"D:\ComfyUI_windows_portable\ComfyUI\models"
            if not os.path.isdir(models_dir):
                progress_window.enqueue(("log",
                    f"⚠️ Civitai Prep skipped: models dir not found ({models_dir})"))
                return

            progress_window.enqueue(("operation", "🏷️ Civitai Prep: embedding resource hashes..."))
            prep = CivitaiPrep(self.logger, models_dir, api_lookup=True)

            def on_progress(completed, total, filename):
                progress_window.enqueue(("progress", (completed, total, filename)))

            report = prep.process_folder(
                str(output_dir), recursive=True, enrich=True,
                scrub=getattr(self, 'civitai_scrub', True),
                progress_callback=on_progress)
            stats = report['stats']
            progress_window.enqueue(("log",
                f"🏷️ Civitai Prep: {stats['written']} PNGs updated in place, "
                f"{stats['resources_linked']} resource links embedded"))
            for name, kind in report['unresolved'].items():
                progress_window.enqueue(("log", f"⚠️ unresolved {kind}: {name}"))
            for line in self._scrub_log_lines(report):
                progress_window.enqueue(("log", line))
        except Exception as e:
            progress_window.enqueue(("log", f"⚠️ Civitai Prep failed: {e}"))
            self.logger.log_error(f"Chained Civitai Prep failed: {e}", str(output_dir), "Civitai Prep")

    # Sentinel for "use the preset's model" in the specific-model dropdown
    _UPSCALE_USE_PRESET = "(use preset)"

    def _build_upscale_form(self):
        """Build the AI Upscale form."""
        f = self.upscale_frame

        src_row = ctk.CTkFrame(f)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Image Folder",
                      command=lambda: self._choose_directory("source")).pack(side="left")
        self.upscale_src_label = ctk.CTkLabel(src_row, text="No folder selected", text_color="#888")
        self.upscale_src_label.pack(side="left", padx=(10, 0))

        out_row = ctk.CTkFrame(f)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Output Directory (Optional)",
                      command=lambda: self._choose_directory("output")).pack(side="left")
        self.upscale_out_label = ctk.CTkLabel(
            out_row, text="Will create 'upscaled__<size>_<model>' inside the source",
            text_color="#888")
        self.upscale_out_label.pack(side="left", padx=(10, 0))

        models_row = ctk.CTkFrame(f)
        models_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(models_row, text="Models dir:").pack(side="left")
        self.upscale_models_entry = ctk.CTkEntry(models_row, width=380)
        self.upscale_models_entry.insert(0, DEFAULT_UPSCALE_MODELS_DIR)
        self.upscale_models_entry.pack(side="left", padx=(5, 10))
        ctk.CTkButton(models_row, text="↻", width=30,
                      command=self._refresh_upscale_models).pack(side="left")

        model_row = ctk.CTkFrame(f)
        model_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(model_row, text="Content:").pack(side="left")
        self.upscale_preset_var = ctk.StringVar(value=DEFAULT_UPSCALE_PRESET)
        ctk.CTkOptionMenu(model_row, variable=self.upscale_preset_var,
                          values=list(UPSCALE_PRESETS.keys()), width=190,
                          command=lambda _v: self._update_upscale_model_hint()
                          ).pack(side="left", padx=(5, 15))
        ctk.CTkLabel(model_row, text="Model:").pack(side="left")
        self.upscale_model_var = ctk.StringVar(value=self._UPSCALE_USE_PRESET)
        self.upscale_model_menu = ctk.CTkOptionMenu(
            model_row, variable=self.upscale_model_var,
            values=[self._UPSCALE_USE_PRESET], width=240,
            command=lambda _v: self._update_upscale_model_hint())
        self.upscale_model_menu.pack(side="left", padx=(5, 0))

        size_row = ctk.CTkFrame(f)
        size_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(size_row, text="Long edge:").pack(side="left")
        self.upscale_target_var = ctk.StringVar(value=DEFAULT_TARGET_SIZE)
        self.upscale_target_menu = ctk.CTkOptionMenu(
            size_row, variable=self.upscale_target_var,
            values=list(TARGET_SIZES.keys()), width=120,
            command=self._on_upscale_target_change)
        self.upscale_target_menu.pack(side="left", padx=(5, 5))
        self.upscale_custom_entry = ctk.CTkEntry(size_row, width=70, placeholder_text="px")
        # packed only for "Custom..."
        ctk.CTkLabel(size_row, text="Format:").pack(side="left", padx=(15, 0))
        self.upscale_format_var = ctk.StringVar(value=list(OUTPUT_FORMATS.keys())[0])
        ctk.CTkOptionMenu(size_row, variable=self.upscale_format_var,
                          values=list(OUTPUT_FORMATS.keys()), width=230).pack(side="left", padx=(5, 10))
        self.upscale_recursive_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(size_row, text="Include subfolders",
                        variable=self.upscale_recursive_var).pack(side="left")

        self.upscale_hint = ctk.CTkLabel(f, text="", text_color="#aaa",
                                         font=ctk.CTkFont(size=11), justify="left")
        self.upscale_hint.pack(padx=15, pady=(5, 15), anchor="w")

        self._refresh_upscale_models()

    def _on_upscale_target_change(self, value):
        if value == "Custom...":
            self.upscale_custom_entry.pack(side="left", padx=(0, 5),
                                           after=self.upscale_target_menu)
        else:
            self.upscale_custom_entry.pack_forget()

    def _refresh_upscale_models(self):
        """Repopulate the specific-model dropdown from the models folder."""
        models = list_upscale_models(self.upscale_models_entry.get().strip())
        self.upscale_model_menu.configure(
            values=[self._UPSCALE_USE_PRESET] + [m.name for m in models])
        if self.upscale_model_var.get() not in [self._UPSCALE_USE_PRESET] + [m.name for m in models]:
            self.upscale_model_var.set(self._UPSCALE_USE_PRESET)
        self._update_upscale_model_hint()

    def _selected_upscale_model(self):
        """Path of the model the current settings will use, or None."""
        models_dir = self.upscale_models_entry.get().strip()
        choice = self.upscale_model_var.get()
        if choice != self._UPSCALE_USE_PRESET:
            for m in list_upscale_models(models_dir):
                if m.name == choice:
                    return m
        return resolve_preset(self.upscale_preset_var.get(), models_dir)

    def _update_upscale_model_hint(self):
        model = self._selected_upscale_model()
        n = len(list_upscale_models(self.upscale_models_entry.get().strip()))
        if model is None:
            text = "⚠️ No upscale models found in that folder."
        else:
            text = (f"🔍 Will use {model.name}  ·  {n} model(s) available.\n"
                    f"Images already at or above the target are copied unchanged; "
                    f"PNG metadata (prompt/workflow) is preserved.")
        self.upscale_hint.configure(text=text)

    def upscale_images(self):
        """Run AI upscaling over the selected folder."""
        if not self.source_dir or not os.path.isdir(self.source_dir):
            messagebox.showerror("Error", "Please select an image folder first.")
            return

        model = self._selected_upscale_model()
        if model is None:
            messagebox.showerror("Error", "No upscale model found — check the models folder.")
            return

        target = TARGET_SIZES.get(self.upscale_target_var.get())
        if target == "custom":
            try:
                target = int(self.upscale_custom_entry.get().strip())
                if not 256 <= target <= 16384:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Error", "Custom size must be a number from 256 to 16384.")
                return

        fmt = OUTPUT_FORMATS.get(self.upscale_format_var.get(), "png")
        recursive = self.upscale_recursive_var.get()
        preset = self.upscale_preset_var.get() \
            if self.upscale_model_var.get() == self._UPSCALE_USE_PRESET else None
        out = self.output_dir or None
        src = self.source_dir

        if not messagebox.askyesno(
                "Confirm AI Upscale",
                f"📋 CONFIRMATION:\n"
                f"   Source: {src}\n"
                f"   Model: {model.name}\n"
                f"   Long edge: {target} px\n"
                f"   Format: {fmt.upper()}\n"
                f"   Subfolders: {'yes' if recursive else 'no'}\n"
                f"   Output: {out or 'new folder inside the source'}\n\n"
                f"Proceed?"):
            return

        sorter = UpscaleSorter(self.logger, model, target_long_edge=target,
                               output_dir=out, output_format=fmt,
                               preset_label=preset)
        out_dir = out or str(sorter._default_output_dir(Path(src)))
        progress_window = ProgressWindow(self, "AI Upscale", out_dir)

        def run():
            try:
                def on_progress(done, total, name):
                    progress_window.enqueue(("progress", (done, total, name)))

                progress_window.enqueue(("operation", f"Upscaling with {model.name}..."))
                result = sorter.process_folder(src, recursive=recursive,
                                               progress_callback=on_progress)
                s = result['stats']
                progress_window.enqueue(("log",
                    f"✅ {s['upscaled']} upscaled, {s['already_large']} already ≥{target}px, "
                    f"{s['failed']} failed"))
                progress_window.enqueue(("complete", s['failed'] == 0 or s['upscaled'] > 0))
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
                self.logger.log_error(f"AI upscale failed: {e}", src, "AI Upscale")

        Thread(target=run, daemon=True).start()

    def _build_civitai_form(self):
        """Build the Civitai Prep form."""
        # Source directory
        src_row = ctk.CTkFrame(self.civitai_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Image Folder",
                      command=lambda: self._choose_directory("source")).pack(side="left")
        self.civitai_src_label = ctk.CTkLabel(src_row, text="No folder selected", text_color="#888")
        self.civitai_src_label.pack(side="left", padx=(10, 0))

        # Models directory
        models_row = ctk.CTkFrame(self.civitai_frame)
        models_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(models_row, text="Models dir:").pack(side="left")
        self.civitai_models_entry = ctk.CTkEntry(models_row, width=380)
        self.civitai_models_entry.insert(0, r"D:\ComfyUI_windows_portable\ComfyUI\models")
        self.civitai_models_entry.pack(side="left", padx=(5, 0))

        # Options
        opts = ctk.CTkFrame(self.civitai_frame)
        opts.pack(fill="x", padx=15, pady=5)

        self.civitai_api_var = ctk.BooleanVar(value=True)
        self.civitai_inplace_var = ctk.BooleanVar(value=False)
        self.civitai_strip_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(opts, text="Civitai API lookup", variable=self.civitai_api_var).pack(side="left", padx=(0, 15))
        ctk.CTkCheckBox(opts, text="Rewrite in place", variable=self.civitai_inplace_var).pack(side="left", padx=(0, 15))
        ctk.CTkCheckBox(opts, text="Strip workflow JSON", variable=self.civitai_strip_var).pack(side="left")

        # Prompt Scrubber. The plain bool mirrors the checkbox so sort worker
        # threads (the 🏷️ chain) can read it without touching Tk.
        scrub_row = ctk.CTkFrame(self.civitai_frame)
        scrub_row.pack(fill="x", padx=15, pady=5)
        self.civitai_scrub_var = ctk.BooleanVar(value=True)
        self.civitai_scrub = True

        def on_scrub_toggle():
            self.civitai_scrub = bool(self.civitai_scrub_var.get())

        self.civitai_scrub_check = ctk.CTkCheckBox(
            scrub_row, text="🧽 Scrub prompts", variable=self.civitai_scrub_var,
            command=on_scrub_toggle)
        self.civitai_scrub_check.pack(side="left", padx=(0, 15))
        ctk.CTkButton(scrub_row, text="✏️ Edit rules", width=110,
                      command=self._edit_scrub_rules).pack(side="left")

        # Info
        ctk.CTkLabel(
            self.civitai_frame,
            text="🏷️ Embeds Model/LoRA/VAE hashes + Civitai resource IDs into PNG metadata so Civitai\n"
                 "auto-detects every resource on upload. Default writes copies into 'civitai_ready/'.\n"
                 "🧽 Scrub prompts rewrites flagged words from scrub_rules.txt (positive prompt only).",
            text_color="#aaa", font=ctk.CTkFont(size=11), justify="left",
        ).pack(padx=15, pady=(5, 15))

    def _edit_scrub_rules(self):
        """Open the Prompt Scrubber rules in Notepad (created from the default)."""
        sorter_dir = os.path.dirname(os.path.abspath(__file__))
        path = ensure_user_rules(sorter_dir)
        if path is None:
            messagebox.showerror(
                "Rules not found",
                f"The starter rules file is missing:\n{os.path.join(sorter_dir, DEFAULT_RULES_NAME)}")
            return
        subprocess.Popen(["notepad", str(path)])

    @staticmethod
    def _scrub_log_lines(report):
        """Progress-log lines for a prep report's scrub results."""
        scrub = report.get('scrub') or {}
        if not scrub.get('enabled'):
            return [scrub['warning']] if scrub.get('warning') else []
        lines = [f"⚠️ scrub rules {err}" for err in scrub.get('rule_errors', [])]
        lines.append(CivitaiPrep.scrub_summary(scrub))
        return lines

    def civitai_prep(self):
        """Run Civitai Prep on the selected folder."""
        if not self.source_dir or not os.path.isdir(self.source_dir):
            messagebox.showerror("Error", "Please select an image folder first.")
            return

        models_dir = self.civitai_models_entry.get().strip()
        if not os.path.isdir(models_dir):
            messagebox.showerror("Error", f"Models directory not found:\n{models_dir}")
            return

        png_count = len([f for f in os.listdir(self.source_dir) if f.lower().endswith('.png')])
        if png_count == 0:
            messagebox.showerror("Error", "No PNG files found in the selected folder.")
            return

        enrich = self.civitai_api_var.get()
        in_place = self.civitai_inplace_var.get()
        strip = self.civitai_strip_var.get()
        scrub = bool(self.civitai_scrub_var.get())

        if not messagebox.askyesno(
                "Confirm Civitai Prep",
                f"📋 CONFIRMATION:\n"
                f"   Source: {self.source_dir}  ({png_count} PNGs)\n"
                f"   Models: {models_dir}\n"
                f"   API lookup: {'Yes' if enrich else 'No'}\n"
                f"   Output: {'REWRITE IN PLACE' if in_place else 'copies in civitai_ready/'}\n"
                f"   Workflow JSON: {'stripped' if strip else 'preserved'}\n"
                f"   Scrub prompts: {'Yes (scrub_rules.txt)' if scrub else 'No'}\n\n"
                f"Proceed?"):
            return

        out_dir = self.source_dir if in_place else os.path.join(self.source_dir, "civitai_ready")
        progress_window = ProgressWindow(self, "Civitai Prep", out_dir)

        src = self.source_dir

        def run_prep():
            try:
                prep = CivitaiPrep(self.logger, models_dir, api_lookup=enrich)

                def on_progress(completed, total, filename):
                    progress_window.enqueue(("progress", (completed, total, filename)))

                report = prep.process_folder(
                    src,
                    in_place=in_place,
                    clean_level='strip' if strip else 'keep',
                    enrich=enrich,
                    scrub=scrub,
                    progress_callback=on_progress,
                )
                stats = report['stats']
                progress_window.enqueue(("log",
                    f"✅ {stats['written']} written, {stats['resources_linked']} resources linked, "
                    f"{stats['skipped_no_metadata']} without metadata, {stats['failed']} failed"))
                for name, kind in report['unresolved'].items():
                    progress_window.enqueue(("log", f"⚠️ unresolved {kind}: {name}"))
                for line in self._scrub_log_lines(report):
                    progress_window.enqueue(("log", line))
                progress_window.enqueue(("complete", True))
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
                self.logger.log_error(f"Civitai Prep failed: {e}", src, "Civitai Prep")

        Thread(target=run_prep, daemon=True).start()

    def _build_metadata_form(self):
        """Build metadata generation form"""
        # Source directory
        src_row = ctk.CTkFrame(self.metadata_frame)
        src_row.pack(fill="x", padx=15, pady=(15, 5))
        ctk.CTkButton(src_row, text="📁 Select Source Directory", command=lambda: self._choose_directory("source")).pack(side="left")
        self.metadata_src_label = ctk.CTkLabel(src_row, text="output", text_color="#888")
        self.metadata_src_label.pack(side="left", padx=(10, 0))
        
        # Output directory
        out_row = ctk.CTkFrame(self.metadata_frame)
        out_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(out_row, text="📂 Select Output Directory", command=lambda: self._choose_directory("output")).pack(side="left")
        self.metadata_out_label = ctk.CTkLabel(out_row, text="No folder selected", text_color="#888")
        self.metadata_out_label.pack(side="left", padx=(10, 0))
        
        # Options
        opts = ctk.CTkFrame(self.metadata_frame)
        opts.pack(fill="x", padx=15, pady=5)
        
        self.metadata_overwrite_var = ctk.BooleanVar(value=False)
        self.metadata_recursive_var = ctk.BooleanVar(value=True)
        
        ctk.CTkCheckBox(opts, text="Overwrite existing metadata files", variable=self.metadata_overwrite_var).pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(opts, text="Include subdirectories", variable=self.metadata_recursive_var).pack(side="left")
        
        # Info
        info_label = ctk.CTkLabel(self.metadata_frame, 
                                 text="📄 Generate metadata text files without moving or organizing images",
                                 text_color="#aaa", font=ctk.CTkFont(size=11))
        info_label.pack(padx=15, pady=(5, 15))
    
    def _choose_directory(self, dir_type):
        """Choose directory and update appropriate labels"""
        if dir_type == "source":
            # Start dialog in current source directory or ComfyUI output default
            initial_dir = self.source_dir if self.source_dir and os.path.exists(self.source_dir) else r"D:\ComfyUI_windows_portable\ComfyUI\output"
            directory = filedialog.askdirectory(title="Select Source Directory", initialdir=initial_dir)
            if directory:
                self.source_dir = directory
                # Update current mode's source label
                if self.mode_var.get() == "Sort by Checkpoint":
                    self.checkpoint_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Search & Sort":
                    self.search_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Sort by Color":
                    self.color_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Sort by Tag":
                    self.tag_src_label.configure(text=directory)
                elif self.mode_var.get() == "Flatten Images":
                    self.flatten_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Sort by LoRA Stack":
                    self.lora_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Manual Sort (Triage)":
                    self.manual_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Manual Crop":
                    self.crop_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Civitai Prep":
                    self.civitai_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "AI Upscale":
                    self.upscale_src_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Generate Metadata":
                    self.metadata_src_label.configure(text=os.path.basename(directory))

                self.log_message(f"📁 Source directory selected: {directory}")
        
        elif dir_type == "output":
            directory = filedialog.askdirectory(title="Select Output Directory")
            if directory:
                self.output_dir = directory
                # Update current mode's output label
                if self.mode_var.get() == "Sort by Checkpoint":
                    self.checkpoint_out_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Search & Sort":
                    self.search_out_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Sort by Color":
                    self.color_out_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Flatten Images":
                    self.flatten_out_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Sort by LoRA Stack":
                    self.lora_out_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Extract Images":
                    self.extract_out_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "AI Upscale":
                    self.upscale_out_label.configure(text=os.path.basename(directory))
                elif self.mode_var.get() == "Generate Metadata":
                    self.metadata_out_label.configure(text=os.path.basename(directory))

                self.log_message(f"📂 Output directory selected: {directory}")
    
    def _switch_mode(self, choice=None):
        """Switch between different sorting modes"""
        # Hide all frames
        for frame in [self.checkpoint_frame, self.lora_frame, self.search_frame, self.color_frame, self.tag_frame, self.flatten_frame, self.extract_frame, self.upscale_frame, self.manual_frame, self.crop_frame, self.dup_frame, self.dataset_frame, self.civitai_frame, self.metadata_frame, self.logs_frame]:
            frame.pack_forget()
        
        # Show selected frame
        mode = self.mode_var.get()
        if mode == "Sort by Checkpoint":
            self.checkpoint_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("🎯 Checkpoint sorting mode selected")
        elif mode == "Sort by LoRA Stack":
            self.lora_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("🎨 LoRA stack sorting mode selected")
        elif mode == "Search & Sort":
            self.search_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("🔍 Search & sort mode selected")
        elif mode == "Sort by Color":
            self.color_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("🌈 Color sorting mode selected")
        elif mode == "Sort by Tag":
            self.tag_frame.pack(fill="x", padx=0, pady=0)
            self.tag_src_label.configure(text=self.source_dir or "No folder selected")
            self.log_message("🏷️ Tag sorting mode selected")
        elif mode == "Flatten Images":
            self.flatten_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("📂 Flatten images mode selected")
        elif mode == "Extract Images":
            self.extract_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("📦 Extract images mode selected")
        elif mode == "AI Upscale":
            self.upscale_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("🔍 AI upscale mode selected")
        elif mode == "Manual Sort (Triage)":
            self.manual_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("🖼️ Manual sort (triage) mode selected")
        elif mode == "Manual Crop":
            self.crop_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("✂️ Manual crop mode selected")
        elif mode == "Find Duplicates":
            self.dup_frame.pack(fill="x", padx=0, pady=0)
            self._dup_refresh_trash()
            self.log_message("🔍 Find duplicates mode selected")
        elif mode == "Dataset Builder":
            self.dataset_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("📚 Dataset builder mode selected")
        elif mode == "Civitai Prep":
            self.civitai_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("🏷️ Civitai Prep mode selected")
        elif mode == "Generate Metadata":
            self.metadata_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("📄 Generate metadata mode selected")
        elif mode == "View Session Logs":
            self.logs_frame.pack(fill="x", padx=0, pady=0)
            self.log_message("📊 View logs mode selected")
    
    def log_message(self, message):
        """Add message to status log"""
        self.status_text.insert("end", f"{message}\n")
        self.status_text.see("end")
        self.update()
    
    def run_operation(self):
        """Run the selected operation"""
        mode = self.mode_var.get()
        
        if mode == "Sort by Checkpoint":
            self.sort_by_checkpoint()
        elif mode == "Sort by LoRA Stack":
            self.sort_by_lora_stack()
        elif mode == "Search & Sort":
            self.search_and_sort()
        elif mode == "Sort by Color":
            self.sort_by_color()
        elif mode == "Sort by Tag":
            self.sort_by_tag()
        elif mode == "Flatten Images":
            self.flatten_images()
        elif mode == "Extract Images":
            self.extract_images()
        elif mode == "AI Upscale":
            self.upscale_images()
        elif mode == "Manual Sort (Triage)":
            self.manual_sort()
        elif mode == "Manual Crop":
            self.manual_crop()
        elif mode == "Find Duplicates":
            self.find_duplicates()
        elif mode == "Dataset Builder":
            self._dataset_build()
        elif mode == "Civitai Prep":
            self.civitai_prep()
        elif mode == "Generate Metadata":
            self.generate_metadata()
        elif mode == "View Session Logs":
            self.view_session_logs()
    
    def sort_by_checkpoint(self):
        """Sort images by checkpoint - matches main.py exactly"""
        if not self.source_dir:
            messagebox.showerror("Error", "Please select a source directory")
            return
        
        if not os.path.exists(self.source_dir):
            messagebox.showerror("Error", "Source directory does not exist")
            return
        
        # Count PNG files
        png_files = [f for f in os.listdir(self.source_dir) if f.lower().endswith('.png')]
        if not png_files:
            messagebox.showerror("Error", "No PNG files found in source directory")
            return
        
        self.log_message(f"📊 Found {len(png_files)} PNG files to sort")
        
        # Get output directory
        output_dir = self.output_dir if self.output_dir else os.path.join(self.source_dir, "sorted")
        
        # Get user options
        move_files = self.checkpoint_move_var.get()
        create_metadata = self.checkpoint_metadata_var.get()
        rename_files = self.checkpoint_rename_var.get()
        user_prefix = self.checkpoint_prefix_entry.get().strip() if rename_files else ""
        group_by_lora = self.checkpoint_grouping_var.get() == "Checkpoint + LoRA Stack"
        
        # Validate prefix if renaming
        if rename_files and not user_prefix:
            messagebox.showerror("Error", "Prefix is required for renaming. Using default 'image'.")
            user_prefix = "image"
        
        # Confirm operation
        operation = "MOVE" if move_files else "COPY"
        grouping = "Checkpoint + LoRA Stack" if group_by_lora else "Checkpoint Only"
        
        confirmation = messagebox.askyesno(
            "Confirm Checkpoint Sorting",
            f"📋 CONFIRMATION:\n" +
            f"   Source: {self.source_dir}\n" +
            f"   Output: {output_dir}\n" +
            f"   Files: {len(png_files)} PNG files\n" +
            f"   Operation: {operation}\n" +
            f"   Metadata files: {'Yes' if create_metadata else 'No'}\n" +
            f"   Grouping: {grouping}\n" +
            f"   Rename files: {'Yes' if rename_files else 'No'}\n" +
            (f"   Naming pattern: {user_prefix}_img1, {user_prefix}_img2, etc.\n" if rename_files and user_prefix else "") +
            f"\nProceed with sorting?"
        )
        
        if not confirmation:
            return
        
        # Show progress window and run in background
        progress_window = ProgressWindow(self, "Sorting by Checkpoint", output_dir)
        
        def run_sort():
            try:
                sorter = CheckpointSorter(self.logger)
                
                # Set up progress callback
                def progress_callback(completed, total, current_file):
                    progress_window.enqueue(("progress", (completed, total, current_file)))
                
                self.logger.set_progress_callback(progress_callback)
                
                progress_window.enqueue(("operation", "Sorting by checkpoint..."))
                
                results = sorter.sort_by_checkpoint(
                    source_dir=self.source_dir,
                    output_dir=output_dir,
                    move_files=move_files,
                    create_metadata_files=create_metadata,
                    rename_files=rename_files,
                    user_prefix=user_prefix,
                    group_by_lora_stack=group_by_lora
                )
                
                # Show results
                if results:
                    stats = results.get('sorter_stats', {})
                    success_msg = f"✅ SORTING COMPLETE!\n" + \
                                f"   Sorted: {stats.get('sorted_images', 0)}/{stats.get('total_images', 0)} images\n" + \
                                f"   Folders created: {stats.get('folders_created', 0)}\n" + \
                                f"   Unknown checkpoints: {stats.get('unknown_checkpoint', 0)}"
                    progress_window.enqueue(("log", success_msg))

                if self.checkpoint_civitai_var.get():
                    self._chain_civitai_prep(output_dir, progress_window)

                progress_window.enqueue(("complete", True))
                
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
        
        Thread(target=run_sort, daemon=True).start()
    
    def sort_by_lora_stack(self):
        """Sort images by LoRA stack combinations - GUI implementation"""
        if not self.source_dir:
            messagebox.showerror("Error", "Please select a source directory")
            return
        
        if not os.path.exists(self.source_dir):
            messagebox.showerror("Error", "Source directory does not exist")
            return
        
        # Count PNG files
        png_files = [f for f in os.listdir(self.source_dir) if f.lower().endswith('.png')]
        if not png_files:
            messagebox.showerror("Error", "No PNG files found in source directory")
            return
        
        self.log_message(f"📊 Found {len(png_files)} PNG files to sort")
        
        # Get output directory
        output_dir = self.output_dir if self.output_dir else os.path.join(self.source_dir, "lora_sorted")
        
        # Get user options
        move_files = self.lora_move_var.get()
        create_metadata = self.lora_metadata_var.get()
        rename_files = self.lora_rename_var.get()
        user_prefix = self.lora_prefix_entry.get().strip() if rename_files else ""
        
        # Validate prefix if renaming
        if rename_files and not user_prefix:
            messagebox.showerror("Error", "Prefix is required for renaming. Using default 'lora'.")
            user_prefix = "lora"
        
        # Confirm operation
        operation = "MOVE" if move_files else "COPY"
        
        confirmation = messagebox.askyesno(
            "Confirm LoRA Stack Sorting",
            f"📋 CONFIRMATION:\n" +
            f"   Source: {self.source_dir}\n" +
            f"   Output: {output_dir}\n" +
            f"   Files: {len(png_files)} PNG files\n" +
            f"   Operation: {operation}\n" +
            f"   Metadata files: {'Yes' if create_metadata else 'No'}\n" +
            f"   Grouping: LoRA Stack Only\n" +
            f"   Rename files: {'Yes' if rename_files else 'No'}\n" +
            (f"   Naming pattern: {user_prefix}_001, {user_prefix}_002, etc.\n" if rename_files and user_prefix else "") +
            f"\nProceed with sorting?"
        )
        
        if not confirmation:
            return
        
        # Show progress window and run in background
        progress_window = ProgressWindow(self, "Sorting by LoRA Stack", output_dir)
        
        def run_sort():
            try:
                # Create sorter and run operation
                lora_sorter = LoRAStackSorter()
                
                result = lora_sorter.sort_by_lora_stack(
                    source_dir=self.source_dir,
                    output_dir=output_dir,
                    move_files=move_files,
                    create_metadata=create_metadata,
                    rename_files=rename_files,
                    rename_prefix=user_prefix,
                    progress_callback=progress_window.update_progress
                )

                if self.lora_civitai_var.get():
                    self._chain_civitai_prep(output_dir, progress_window)

                # Signal completion
                progress_window.enqueue(("complete", True))
                
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
        
        Thread(target=run_sort, daemon=True).start()
    
    def search_and_sort(self):
        """Search and sort by metadata - matches main.py"""
        if not self.source_dir:
            messagebox.showerror("Error", "Please select a source directory")
            return
        
        # Get search terms
        search_text = self.search_entry.get().strip()
        if not search_text:
            messagebox.showerror("Error", "Please enter search terms")
            return
        
        search_terms = [term.strip() for term in search_text.split(",") if term.strip()]
        
        # Map GUI mode to backend mode
        mode_mapping = {
            "Any term (OR)": "any",
            "All terms (AND)": "all", 
            "Exact match": "exact"
        }
        search_mode = mode_mapping.get(self.search_mode_var.get(), "any")
        case_sensitive = self.search_case_var.get()
        
        # Get output directory
        output_dir = self.output_dir if self.output_dir else os.path.join(self.source_dir, "search_results")
        move_files = self.search_move_var.get()
        
        # Count PNG files
        png_files = [f for f in os.listdir(self.source_dir) if f.lower().endswith('.png')]
        if not png_files:
            messagebox.showerror("Error", "No PNG files found in source directory")
            return
        
        # Confirm operation
        operation = "MOVE" if move_files else "COPY"
        confirmation = messagebox.askyesno(
            "Confirm Search & Sort",
            f"📋 SEARCH CONFIGURATION:\n" +
            f"   Files: {len(png_files)} PNG files\n" +
            f"   Terms: {search_terms}\n" +
            f"   Mode: {search_mode.upper()}\n" +
            f"   Case sensitive: {case_sensitive}\n" +
            f"   Operation: {operation}\n" +
            f"   Output: {output_dir}\n\n" +
            f"Proceed with search?"
        )
        
        if not confirmation:
            return
        
        # Show progress window and run in background
        progress_window = ProgressWindow(self, "Searching & Sorting", output_dir)
        
        def run_search():
            try:
                searcher = MetadataSearchSorter(self.logger)
                
                # Set up progress callback
                def progress_callback(completed, total, current_file):
                    progress_window.enqueue(("progress", (completed, total, current_file)))
                
                self.logger.set_progress_callback(progress_callback)
                
                progress_window.enqueue(("operation", f"Searching for: {', '.join(search_terms)}"))
                
                results = searcher.search_and_sort(
                    source_dir=self.source_dir,
                    output_dir=output_dir,
                    search_terms=search_terms,
                    search_mode=search_mode,
                    move_files=move_files,
                    case_sensitive=case_sensitive
                )
                
                # Show results
                if results:
                    stats = results.get('search_stats', {})
                    success_msg = f"✅ Search complete!\n" + \
                                f"   Found: {stats.get('images_matched', 0)} matching images\n" + \
                                f"   Sorted: {stats.get('images_sorted', 0)} images"
                    progress_window.enqueue(("log", success_msg))
                
                progress_window.enqueue(("complete", True))
                
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
        
        Thread(target=run_search, daemon=True).start()
    
    # ------------------------------------------------------------------ Sort by Tag

    def sort_by_tag(self) -> None:
        """Index the folder, tag what's missing, then open the preview."""
        title = "Sort by Tag"
        if not self.source_dir or not os.path.isdir(self.source_dir):
            messagebox.showerror(title, "Please select a source folder first.")
            return
        source = os.path.abspath(self.source_dir)
        output = os.path.abspath(self._output_root(self.tag_out_entry) or os.path.join(source, TAG_OUTPUT_NAME))
        if os.path.normcase(os.path.realpath(output)) == os.path.normcase(os.path.realpath(source)):
            messagebox.showerror(title, "The output folder can't be the source folder itself. "
                                        "Leave it blank or choose another one.")
            return
        group, move = TAG_GROUPS[self.tag_group_var.get()], self.tag_move_var.get()
        index = self._open_index()
        if index is None:
            return

        def scan(progress_window, progress):
            stats = index.scan([source], progress=progress,
                               cancel=lambda: self._dup_should_cancel(progress_window))
            self.after(0, self.log_message,
                       f"🏷️ Indexed {stats.found} images ({stats.hashed} read, {stats.cached} from cache, "
                       f"{stats.errors} unreadable)")
            if stats.cancelled:
                return None
            rows = eligible_rows(index.rows([source]), source, output)
            return rows, self._tag_read(index, rows, group)

        def scanned(found):
            if found is None:
                self.log_message("🏷️ Stopped while indexing; run it again to continue.")
                return
            rows, tags = found
            if not rows:
                messagebox.showinfo(title, "No images to sort in that folder.")
                return

            def preview(tags):
                TagPreviewWindow(self, index, rows, tags, group, output, move, self.log_message,
                                 self._tag_open_triage)

            missing = len({r.pixel_sha256 for r in rows} - set(tags)) if group.needs_tags else 0
            if not missing:
                preview(tags)
                return

            def unavailable(error):
                if error is not None:
                    messagebox.showerror(title, f"Couldn't download the WD tagger: {error}")
                self.log_message("🏷️ The WD tagger is not downloaded, so nothing was sorted. "
                                 "Shape and Size work without it.")

            def ready():
                if self._gpu_ok(title, "tagging"):
                    self._tag_run(index, rows, group, preview)

            self._ensure_wd(title, ready, unavailable)

        self._tag_work("Indexing images…", scan, scanned)

    @staticmethod
    def _tag_read(index, rows, group) -> dict:
        if not group.needs_tags:
            return {}
        return index.tags_for([r.pixel_sha256 for r in rows], TAG_MODEL,
                              only=[tag for _folder, tags in group.folders for tag in tags])

    def _tag_run(self, index, rows, group, preview) -> None:
        def tag(progress_window, progress):
            def loaded(on_gpu):
                if not on_gpu:
                    warning = "⚠ The tagger is running on the CPU, which is much slower than the GPU."
                    progress_window.enqueue(("log", warning))
                    self.after(0, self.log_message, warning)

            stats = tag_missing(index, rows, self._tag_factory, progress=progress,
                                cancel=lambda: self._dup_should_cancel(progress_window), on_loaded=loaded)
            return stats, ({} if stats.cancelled else self._tag_read(index, rows, group))

        def tagged(found):
            stats, tags = found
            for path, reason in stats.failed[:20]:
                self.log_message(f"  ⚠ Couldn't tag {Path(path).name}: {reason}")
            if len(stats.failed) > 20:
                self.log_message(f"  ⚠ …and {len(stats.failed) - 20} more")
            if stats.cancelled:
                total = len({r.pixel_sha256 for r in rows})
                self.log_message(f"🏷️ Stopped: {stats.cached + stats.tagged} of {total} pictures are tagged. "
                                 "Run it again to continue from there.")
                return
            self.log_message(f"🏷️ Tagged {stats.tagged} pictures ({stats.cached} already tagged, "
                             f"{len(stats.failed)} failed)")
            preview(tags)

        self._tag_work("Tagging pictures…", tag, tagged)

    def _tag_work(self, operation, work, done) -> None:
        """Run work(progress_window, progress) on a worker thread, then done(result) on this one."""
        progress_window = ProgressWindow(self, "Sort by Tag")
        progress_window.protocol("WM_DELETE_WINDOW", progress_window.on_cancel)
        progress_window.enqueue(("operation", operation))
        started = time.monotonic()

        def progress(count, total, name):
            eta = eta_text(count, total, time.monotonic() - started)
            progress_window.enqueue(("progress", (count, total, f"{eta} · {name}" if eta else name)))

        def finish(result, error):
            self._close_progress(progress_window)
            if error is None:
                done(result)
                return
            self.log_message(f"⚠ Sort by Tag failed: {error}")
            messagebox.showerror("Sort by Tag", f"Something went wrong:\n{error}")

        def run():
            result = error = None
            try:
                result = work(progress_window, progress)
            except Exception as e:
                error = str(e) or type(e).__name__
                self.logger.log_error(f"Sort by Tag failed: {error}", self.source_dir, "Sort by Tag")
            self.after(0, finish, result, error)

        Thread(target=run, daemon=True).start()

    def _tag_open_triage(self, folder, bucket_names) -> None:
        """Finish the Unsure folder by hand; the buckets are the folders just written."""
        sorter = ManualSorter(self.logger, folder, bucket_names or ["Keep"])
        sorter.dest_root = Path(folder).parent
        if not sorter.images:
            messagebox.showinfo("Sort by Tag", "The Unsure folder is empty.")
            return
        TriageWindow(self, sorter, self.log_message, crop_defaults=self._crop_defaults())

    def sort_by_color(self):
        """Sort images by color - matches main.py"""
        if not self.source_dir:
            messagebox.showerror("Error", "Please select a source directory")
            return
        
        # Count image files
        from pathlib import Path
        source_path = Path(self.source_dir)
        image_extensions = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.webp'}
        image_files = []
        
        for ext in image_extensions:
            image_files.extend(source_path.glob(f'*{ext}'))
            image_files.extend(source_path.glob(f'*{ext.upper()}'))
        
        if not image_files:
            messagebox.showerror("Error", "No image files found")
            return
        
        self.log_message(f"📊 Found {len(image_files)} image files to sort")
        
        # Get options
        output_dir = self.output_dir if self.output_dir else os.path.join(self.source_dir, "color_sorted")
        move_files = self.color_move_var.get()
        create_metadata = self.color_metadata_var.get()
        rename_files = self.color_rename_var.get()
        user_prefix = self.color_prefix_entry.get().strip() if rename_files else ""
        
        # Tuning values from sliders
        black_level = self.color_black_var.get()
        white_level = self.color_white_var.get()
        gray_sat = self.color_graysat_var.get()
        neutral_dominance = self.color_neutral_var.get()
        people_mode = self.color_people_var.get()

        # Confirm operation
        operation = "MOVE" if move_files else "COPY"
        confirmation = messagebox.askyesno(
            "Confirm Color Sorting",
            f"📋 CONFIRMATION:\n" +
            f"   Source: {self.source_dir}\n" +
            f"   Output: {output_dir}\n" +
            f"   Files: {len(image_files)} image files\n" +
            f"   Operation: {operation}\n" +
            f"   Metadata files: {'Yes' if create_metadata else 'No'}\n" +
            f"   Rename files: {'Yes' if rename_files else 'No'}\n" +
            (f"   Prefix: '{user_prefix}' (e.g. {user_prefix}_red_img1.png)\n" if rename_files and user_prefix else "") +
            f"   Black {black_level:.0%} / White {white_level:.0%} / Purity {gray_sat:.0%} / Neutral dom. {neutral_dominance:.0%}\n" +
            f"   People mode: {'ON (skin ignored)' if people_mode else 'Off'}\n\n" +
            f"Proceed with color sorting?"
        )
        
        if not confirmation:
            return
        
        # Show progress window and run in background
        progress_window = ProgressWindow(self, "Sorting by Color", output_dir)
        
        def run_sort():
            try:
                color_sorter = ColorSorter(self.logger)
                
                # Set up progress callback
                def progress_callback(completed, total, current_file):
                    progress_window.enqueue(("progress", (completed, total, current_file)))
                
                self.logger.set_progress_callback(progress_callback)
                
                progress_window.enqueue(("operation", "Analyzing colors and sorting..."))
                
                success = color_sorter.sort_by_color(
                    source_dir=self.source_dir,
                    output_dir=output_dir,
                    move_files=move_files,
                    create_metadata=create_metadata,
                    rename_files=rename_files,
                    user_prefix=user_prefix,
                    black_level=black_level,
                    white_level=white_level,
                    gray_sat=gray_sat,
                    neutral_dominance=neutral_dominance,
                    people_mode=people_mode,
                )

                if success:
                    progress_window.enqueue(("log", "✅ COLOR SORTING COMPLETE!"))
                    if self.color_civitai_var.get():
                        self._chain_civitai_prep(output_dir, progress_window)

                progress_window.enqueue(("complete", success))
                
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
        
        Thread(target=run_sort, daemon=True).start()
    
    def flatten_images(self):
        """Flatten nested image folders - matches main.py"""
        if not self.source_dir:
            messagebox.showerror("Error", "Please select a source directory")
            return
        
        # Preview first
        flattener = ImageFlattener(self.logger)
        preview_data = flattener.preview_flatten(self.source_dir)
        
        if preview_data['total_images'] == 0:
            messagebox.showerror("Error", "No image files found in directory or subdirectories")
            return
        
        # Get options
        output_dir = self.output_dir if self.output_dir else os.path.join(self.source_dir, "flattened")
        move_files = self.flatten_move_var.get()
        remove_empty = self.flatten_remove_empty_var.get()
        
        # Confirm operation
        operation = "MOVE" if move_files else "COPY"
        confirmation = messagebox.askyesno(
            "Confirm Flatten Images",
            f"📋 CONFIRMATION:\n" +
            f"   Source: {self.source_dir}\n" +
            f"   Target: {output_dir}\n" +
            f"   Images: {preview_data['total_images']} files\n" +
            f"   Folders: {preview_data['folders']} folders\n" +
            f"   Operation: {operation}\n" +
            f"   Remove empty dirs: {'Yes' if remove_empty else 'No'}\n" +
            f"   Duplicates to rename: {preview_data['duplicates']}\n\n" +
            f"Proceed with flattening?"
        )
        
        if not confirmation:
            return
        
        # Show progress window and run in background
        progress_window = ProgressWindow(self, "Flattening Images", output_dir)
        
        def run_flatten():
            try:
                flattener = ImageFlattener(self.logger)
                
                # Set up progress callback
                def progress_callback(completed, total, current_file):
                    progress_window.enqueue(("progress", (completed, total, current_file)))
                
                self.logger.set_progress_callback(progress_callback)
                
                progress_window.enqueue(("operation", "Flattening image folders..."))
                
                success = flattener.flatten_images(
                    source_dir=self.source_dir,
                    target_dir=output_dir,
                    move_files=move_files,
                    remove_empty_dirs=remove_empty
                )
                
                if success:
                    progress_window.enqueue(("log", "✅ IMAGE FLATTENING COMPLETE!"))
                
                progress_window.enqueue(("complete", success))
                
            except Exception as e:
                progress_window.enqueue(("error", str(e)))
        
        Thread(target=run_flatten, daemon=True).start()
    
    def view_session_logs(self):
        """View previous session logs - matches main.py"""
        logs_dir = os.path.join(os.getcwd(), "sort_logs")
        if not os.path.exists(logs_dir):
            messagebox.showerror("Error", "No logs directory found")
            return
        
        log_files = [f for f in os.listdir(logs_dir) if f.startswith('sort_') and f.endswith('.log')]
        
        if not log_files:
            messagebox.showerror("Error", "No log files found")
            return
        
        # Show log selection dialog
        self.show_log_viewer(logs_dir, log_files)
    
    def show_log_viewer(self, logs_dir, log_files):
        """Show a dialog to select and view log files"""
        log_window = ctk.CTkToplevel(self)
        log_window.title("📊 Session Logs")
        log_window.geometry("800x600")
        log_window.transient(self)
        log_window.grab_set()
        
        # Center window
        log_window.update_idletasks()
        x = (log_window.winfo_screenwidth() // 2) - (800 // 2)
        y = (log_window.winfo_screenheight() // 2) - (600 // 2)
        log_window.geometry(f"800x600+{x}+{y}")
        
        # Title
        ctk.CTkLabel(
            log_window,
            text="📊 Previous Session Logs",
            font=ctk.CTkFont(size=18, weight="bold")
        ).pack(pady=15)
        
        # Log file selection
        select_frame = ctk.CTkFrame(log_window)
        select_frame.pack(fill="x", padx=20, pady=(0, 15))
        
        ctk.CTkLabel(select_frame, text="Select log file:", font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=15, pady=(15, 5))
        
        log_var = ctk.StringVar(value=sorted(log_files, reverse=True)[0])
        log_menu = ctk.CTkOptionMenu(
            select_frame,
            variable=log_var,
            values=sorted(log_files, reverse=True)[:10],  # Show last 10 log files
            command=lambda choice: self.load_log_content(logs_dir, choice, log_text)
        )
        log_menu.pack(anchor="w", padx=15, pady=(0, 15))
        
        # Log content area
        log_text = ctk.CTkTextbox(log_window, height=400)
        log_text.pack(fill="both", expand=True, padx=20, pady=(0, 15))
        
        # Load first log file
        self.load_log_content(logs_dir, log_var.get(), log_text)
        
        # Close button
        ctk.CTkButton(
            log_window,
            text="Close",
            command=log_window.destroy,
            width=100
        ).pack(pady=(0, 20))
    
    def load_log_content(self, logs_dir, log_file, text_widget):
        """Load and display log file content"""
        try:
            log_path = os.path.join(logs_dir, log_file)
            with open(log_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            text_widget.delete("1.0", "end")
            text_widget.insert("1.0", content)
            
        except Exception as e:
            text_widget.delete("1.0", "end")
            text_widget.insert("1.0", f"Error loading log file: {e}")

    def generate_metadata(self):
        """Generate metadata files without moving or organizing images"""
        if not self.source_dir:
            messagebox.showerror("Error", "Please select a source directory")
            return
        
        if not self.output_dir:
            messagebox.showerror("Error", "Please select an output directory")
            return
        
        if not os.path.exists(self.source_dir):
            messagebox.showerror("Error", "Source directory does not exist")
            return
        
        # Get user options
        overwrite_existing = self.metadata_overwrite_var.get()
        include_subdirs = self.metadata_recursive_var.get()
        
        self.log_message("📄 Starting metadata generation...")
        
        try:
            # Create and run progress window
            progress_window = ProgressWindow(
                parent=self,
                title="Generating Metadata",
                output_dir=self.output_dir
            )
            
            # Create metadata generator and run operation
            metadata_gen = MetadataGenerator()
            
            def run_generation():
                result = metadata_gen.generate_metadata_files(
                    source_dir=self.source_dir,
                    output_dir=self.output_dir,
                    overwrite_existing=overwrite_existing,
                    include_subdirectories=include_subdirs,
                    progress_callback=progress_window.update_progress
                )
                
                # Extract stats for display
                generator_stats = result.get('generator_stats', {})
                success = generator_stats.get('processed_images', 0) > 0
                
                # Log summary to the progress window
                if success:
                    progress_window.log_message(f"✅ Generated {generator_stats.get('metadata_files_created', 0)} metadata files")
                    progress_window.log_message(f"📊 Processed {generator_stats.get('processed_images', 0)} images")
                else:
                    progress_window.log_message("❌ No files were processed")
                
                # Complete the progress window
                progress_window.on_complete(success)
            
            # Run in separate thread
            import threading
            thread = threading.Thread(target=run_generation)
            thread.daemon = True
            thread.start()
            
        except Exception as e:
            self.log_message(f"❌ Error during metadata generation: {str(e)}")
            messagebox.showerror("Error", f"Failed to generate metadata: {str(e)}")

def main():
    """Launch the Sorter 3.0 GUI"""
    try:
        app = SorterGUI()
        app.mainloop()
    except Exception as e:
        print(f"Error launching GUI: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
