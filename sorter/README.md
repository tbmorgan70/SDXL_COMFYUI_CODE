# 🚀 Sorter 3.0 - Production Release

**Advanced ComfyUI Image Organizer - Clean, Fast, Reliable**

> ⭐ **Part of SDXL_COMFYUI_CODE v3.1**  
> This is the main production sorter tool. For other tools, see the [main repository README](../README.md).

## 🆕 What's New in 3.0

- **📦 Extract Images** — pull images out of PDF/EPUB/MOBI/CBR/CBZ files with auto-crop presets (SDXL training sizes, social ratios, and more) and optional face-centered cropping; chain straight into sorting
- **🖼️ Manual Sort (Triage)** — keyboard-driven visual gallery: view full-size, press 1-4 to bucket each image into custom-named folders (plus Trash), then execute the moves
- **🔍 Find Duplicates (3.7)** — scan the folders you pick, review identical copies in bulk and look-alikes in pre-ticked pages, keep the highest-resolution copy; extras go to a restorable `_duplicates_trash`
- **✂️ Manual Crop (3.6)** — press C in Triage (or use the Manual Crop mode): a fixed frame at an exact preset size with the image floating underneath; drag, scroll, Enter saves a metadata-preserving copy to `cropped__<W>x<H>/`
- **📚 Dataset Builder (3.10)** — folders → review grid → captions with style words stripped and a trigger word → a LoRA training folder of numbered images + `.txt` files
- **🏷️ Sort by Tag (3.11)** — sort by framing, pose, setting, hair color, medium, shape or size; see every folder in a preview before anything is copied or moved
- **🧍 People mode for Sort by Color (3.9)** — ignores skin so photos of people sort by clothes and room instead of Brown; white rooms go White, close-ups in black go Black
- **🌈 Color engine rewrite** — HSV pixel voting with chromatic priority; dark images classify correctly and four intuitive sliders replace the old dark threshold

See [CHANGELOG.md](CHANGELOG.md) for full details.

## Quick Start

### GUI Version (Recommended)
```bash
python gui.py
```

### Command Line Version
```bash
python main.py
```

## Features

### 🎯 Sort by Base Checkpoint
- Organizes images by their base model (SDXL, Pony, etc.)
- Smart model detection from metadata
- Optional LoRA stack grouping
- **Your #1 priority feature!**

### 🧬 Sort by LoRA Stack ✨ *NEW!*
- **Groups images by identical LoRA combinations**
- Ignores checkpoints, VAEs, and CLIP strength variations
- Perfect for finding images with the same style effects
- Windows path-length optimized with smart folder naming
- Handles complex multi-LoRA workflows seamlessly

### 📄 Generate Metadata Only ✨ *NEW!*
- **Extract metadata without moving or organizing images**
- Creates comprehensive .txt files alongside images
- Perfect for analysis and cataloging workflows
- No file disruption - pure metadata extraction
- Batch processing with progress tracking

### 📁 Auto-Open Output Folder ✨ *NEW!*
- **Automatically opens result folder after operations**
- Cross-platform support (Windows, macOS, Linux)
- Instant access to your organized images
- Smart detection of operation completion

### 🔍 Search & Sort by Metadata
- Find images by LoRAs, prompts, settings, etc.
- Flexible search modes (ANY, ALL, EXACT)
- Case-sensitive options

### 🌈 Sort by Color
- Organizes by dominant colors (red, blue, green, etc.)
- Supports all image formats (PNG, JPG, GIF, BMP, TIFF, WebP)
- Four sliders: Black level, White level, Color purity, Neutral dominance
- **🧍 People mode** — leaves skin out of the vote, so photos of people sort by clothes and surroundings

### 🏷️ Sort by Tag ✨ *NEW in 3.11!*
Sorts a folder, subfolders included, by what is in the pictures.
1. Pick the source folder, what to **Sort by**, and **Move files** if you don't want copies. The output is
   `tag_sorted` inside the source folder unless you choose another.
2. **Framing, Pose, Setting, Hair Color** and **Medium** use the WD tagger (about 0.15 s per picture on an RTX 4060
   card; it asks before its one-time 1.3 GB download). Pictures are tagged once and remembered. **Shape** and
   **Size** need no tagging.
3. **Preview**: folders with counts on the left, thumbnails with tag and score on the right. Move **Certainty** to
   be stricter or looser, untick folders you don't want, then **Copy** or **Move**.
4. **Unsure** holds everything below the certainty, and pictures the group doesn't fit (a landscape has no
   framing). Lower Certainty to shrink it, or finish it by hand with **Open Unsure in Triage**.

Nothing is overwritten, and `tag_sort_log.csv` in the output folder lists where every file came from and went.

### 📂 Flatten Image Folders
- Consolidates nested folders into one directory
- Smart duplicate handling with automatic renaming
- Optional empty folder cleanup

### 🧽 Prompt Scrubber (Civitai Prep) ✨ *NEW in 3.8!*
- Rewrites words that get images blocked on Civitai before prep writes the prompt
  (positive prompt only; the negative is left alone)
- Rules live in `scrub_rules.txt`. Click **✏️ Edit rules** on the Civitai Prep tab to open them in Notepad:
  ```
  teen girl        => young woman
  Audrey Hepburn   => (remove)
  child            => (flag)
  re:in her late teens,? or early 20s => in her early 20s
  ```
- Matching ignores case and only hits whole words. `(flag)` changes nothing and lists the image in
  `scrub_report.txt` for you to check
- Uncheck **🧽 Scrub prompts** to turn it off; CLI: `--no-scrub`, `--rules PATH`

### 📚 Dataset Builder ✨ *NEW in 3.10!*
Builds a LoRA training folder from one or more image folders. Sources are only read; everything is written as copies.
1. **Dataset Builder** mode: add source folders, pick an output folder, a dataset name, a trigger word, the
   caption format and the tagger, then **📚 Build…**.
2. **Review**: a grid with tick boxes and badges (near-duplicate starts unticked, similar, small under
   0.85 MP, text = the caption mentions a watermark/signature/logo, flag, meta). Click an image for a
   larger preview and its caption; **Crop…** opens Manual Crop (cut at source resolution, then captioned
   again); **Reject** unticks. Keys: arrows, Space, C.
3. **Caption kept images**: Florence-2 PromptGen from your ComfyUI `models\LLM` folder (no download) on a
   background thread; results are cached, so re-opening is instant. Optional WD tagger (tags only, with
   scores): the first use shows its download size and asks.
4. **Caption formats**: *Tags + sentence* (default), *Tags* (Illustrious/Pony-style), *Sentence*.
5. **Style rules**: `style_rules.txt` in the dataset folder (copied from `style_rules.default.txt`; **Edit
   style rules** opens Notepad) removes words that describe the style (vintage, illustration, pin-up, ...)
   so the LoRA learns it from the pictures. Same format as `scrub_rules.txt`.
6. **Flagged words**: words marked `(flag)` in `scrub_rules.txt` give a red badge and **block Write
   dataset** until the caption is edited or the image unticked.
7. **Write dataset**: `<output>\<name>\0001.png`, `0001.txt`, ..., `dataset.json`, `style_rules.txt`. Edited
   captions win and are remembered; re-writing replaces only the files the manifest lists, and it
   refuses (writing nothing) if your own numbered files (`0001.png`, ...) are in the way. Re-opening
   a dataset reads its captions back from the cache, so Write right away keeps them.
8. **TagGUI**: open the dataset folder there for bulk tag edits; it reads the same `.txt` files.
Needs about 2.5 GB of free VRAM for PromptGen; it is released when captioning ends. If ticked images
have no caption, Write dataset lists them and asks before writing them with only the trigger word.

### 📊 Session Logs
- View detailed logs of previous operations
- Error tracking and performance statistics
- Comprehensive audit trail

## Installation

1. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the Application:**
   - GUI: `python gui.py`
   - CLI: `python main.py`

## 🚀 New Feature Guide

### 🧬 LoRA Stack Sorting
Perfect for finding images that use identical LoRA combinations:

1. Select **"Sort by LoRA Stack"** from the dropdown
2. Choose your ComfyUI output folder
3. Images will be grouped by their exact LoRA combinations:
   ```
   output/lora_sorted/
   ├── DetailTweaker_and_FilmGrain/     # Images with these 2 LoRAs
   ├── CyberPunk_and_Neon_and_Glitch/ # Images with these 3 LoRAs  
   ├── Glitchcore_SDXL/                # Images with this 1 LoRA
   └── no_loras/                       # Images without LoRAs
   ```

### 📄 Metadata-Only Mode
Extract comprehensive metadata without disrupting your file organization:

1. Select **"Generate Metadata"** from the dropdown
2. Choose source folder with your images
3. Creates detailed .txt files alongside each image:
   ```
   my_image.png
   my_image.txt  ← Contains: checkpoint, LoRAs, prompts, settings
   ```

### 📁 Auto-Open Results
Every operation now ends with the **"📁 Open Output Folder"** button:
- Automatically appears after successful operations
- Cross-platform folder opening (Windows Explorer, macOS Finder, Linux file manager)
- Instant access to your organized results

## 📚 Documentation

### Sorter-Specific Documentation
- **✨ [FEATURE_SHOWCASE.md](FEATURE_SHOWCASE.md)** - Comprehensive guide to all features with examples
- **📋 [CHANGELOG.md](CHANGELOG.md)** - Complete version history and new features
- **🔧 [UPDATE_NOTES.md](UPDATE_NOTES.md)** - Update and migration information
- **🧪 [FEATURE_METADATA_PRESERVATION.md](FEATURE_METADATA_PRESERVATION.md)** - Metadata handling details

### Repository Documentation
- **[Main README](../README.md)** - Repository overview with documentation navigator
- **[ARCHITECTURE.md](../docs/ARCHITECTURE.md)** - System design and sorter architecture
- **[DEVELOPMENT_GUIDE.md](../docs/DEVELOPMENT_GUIDE.md)** - Setup, coding standards, testing patterns
- **[KNOWLEDGE_INDEX.md](../KNOWLEDGE_INDEX.md)** - Complete documentation index

### Other Tools in This Repository
- **[Builder Suite](../builder/README.md)** - Prompt generation tools (13 HTML builders)
- **[Modular Builder](../modular_builder/README.md)** - CSV-based category management
- **[CivitAI Converter](../civitai_converter/COMFYUI_TO_CIVITAI_README.md)** - Workflow format converter

## GUI Features

- **Compact Design:** 750x700 window fits perfectly on any screen
- **Real-time Progress:** Live progress tracking with auto-close on completion
- **Dark Theme:** Modern CustomTkinter interface
- **Smart Confirmations:** Detailed operation previews before execution
- **Error Handling:** Clear error messages and logging

## Requirements

- Python 3.7+
- CustomTkinter (for GUI)
- Pillow (for image processing)
- Standard libraries: json, pathlib, threading, queue

## File Operations

- **Copy Mode (Default):** Preserves original files
- **Move Mode:** Transfers files to new locations
- **Metadata Files:** Optional .txt files with image details
- **Smart Renaming:** Handles filename conflicts automatically

## Supported Formats

- **Images:** PNG, JPG, JPEG, GIF, BMP, TIFF, WebP
- **Metadata:** ComfyUI PNG metadata extraction
- **Output:** Organized folder structure with optional metadata files

## Logging

All operations are logged to `sort_logs/` directory:
- Detailed operation logs
- Error tracking
- Performance statistics
- File processing history

---

**Built for Production Use - Reliable, Fast, User-Friendly**

**Last Updated:** July 12, 2026 (v3.0.0)  
**Part of:** SDXL_COMFYUI_CODE v3.1 - Sorter 3.0

*Clean codebase extracted from development version - ready for deployment*
