# Dataset Builder — design (2026-12-06)

## Why
The user wants tags and captions in Sorter so it can produce **LoRA source material**. The LoRAs are
**styles** (no characters beyond general physical descriptions), built mostly from extracted image sets
(e.g. `sdxl_reference_collection\sdxl_reference_images2\Sirens_pinups_david_wright`, `pulp_motels`) and
optionally from their own ComfyUI generations.

Today a dataset is assembled by hand: copy a folder, weed out duplicates and junk, crop out watermarks,
then caption somewhere else. Their ComfyUI workflow already runs Florence-2 PromptGen v2.0
(`prompt_gen_mixed_caption_plus`), but its tags are weak, and a generated image's prompt is a caption of
its *reference* image, not of the image itself, so it can't be used as that image's training caption.

For a style LoRA the hard part is not finding the images (a set is usually one folder) but **culling,
de-duplicating, cropping and captioning** them, with the style itself left out of the captions so it
binds to a trigger word.

## Goals
- Pick one or more source folders (extracted sets and/or ComfyUI output) and a dataset name.
- Review every image in a grid: keep or reject, see warnings (near-duplicate, small, watermark), open
  Manual Crop on any image.
- Caption and tag each kept image with a local model; strip style words; add a trigger word.
- Show the final caption per image and let the user edit it before writing.
- Write a training folder: image copies + same-name `.txt` captions + a manifest.
- Cache captions/tags so re-opening or re-building a dataset is instant.

## Non-goals (slice 1)
- Searching the whole library by tag, checkpoint, LoRA or prompt — that is **slice 2** (below).
- Training. Sorter stops at a ready folder.
- A full caption editor with tag lists and find/replace across a set — TagGUI already does this and reads
  the same `.txt` files; the user can open the dataset folder there.
- Face/character features (find by face, group by face).
- Sort by Tag, a web view for the dashboard, XMP/IPTC export.

## Anti-goals
- Changing, moving or renaming any source image. The builder only reads sources and writes copies.
- Captions that describe the style (that defeats a style LoRA).
- Downloading a model without asking first.
- Holding GPU memory after a run, or starting a model when ComfyUI has left too little VRAM.
- A blocked GUI while models load or caption.

## Approaches considered
- **A. Dataset Builder in Sorter, two slices (chosen by the user).** Slice 1: folders → review → caption →
  training folder. Slice 2: search the index to pull images in from the whole library. Reuses the image
  index, Find Duplicates' look-alike check, Manual Crop, and the Prompt Scrubber engine.
- B. Caption-only step: the user assembles the folder by hand, Sorter only captions. Small, but overlaps
  TagGUI and leaves culling/dedupe manual.
- C. Caption in a ComfyUI batch workflow. No Sorter code, but no culling or dedupe, fragile file pairing,
  and it occupies the generation GPU. Ruled out.

## Decided with the user
- Approach A, built in two slices; this document specifies slice 1 in full and sketches slice 2.
- Scope: generated images **and** extracted sets.
- Style LoRAs; captions describe content, not style.
- A caption with a flagged word (from `scrub_rules.txt`) gets a badge and blocks writing until it is
  edited or the image is unticked.

## Measured (2026-12-06, RTX 4060 8 GB, Sorter's Python 3.11.9)
- `Florence-2-large-PromptGen-v2.0` is already on disk at
  `D:\ComfyUI_windows_portable\ComfyUI\models\LLM\Florence-2-large-PromptGen-v2.0` (3.1 GB).
- It loads in Sorter's Python (transformers 4.44.2) with `trust_remote_code=True`, the `flash_attn`
  import patched out, `attn_implementation="sdpa"`, fp16 — and **`use_fast=False`** for the processor
  (tokenizers 0.19.1 can't parse the fast `tokenizer.json`).
- 5.8 s load, **1.65 GB VRAM**, ~1.9 s for `<GENERATE_TAGS>` and ~1.4 s for `<MORE_DETAILED_CAPTION>`
  per image (num_beams 3). ComfyUI was holding 3.3 GB at the time; both fit.
- Sample on a David Wright pin-up: tags were sensible danbooru tags; the caption started "A vintage
  illustration …" (style words to strip), mentioned "a watermark in the bottom right corner" (useful as
  a warning) and **contradicted itself** ("wearing a black dress … completely nude"). Captions need a
  human look — hence the editable caption in the review grid.
- No WD tagger is installed (no ONNX models in ComfyUI or custom_nodes). `onnxruntime-gpu` 1.19.2 with
  CUDA is installed.

## Design (slice 1)

### Where it lives
- New tab **📚 Dataset** in `SorterGUI` (sorter/gui.py): dataset name, source folders list (add/remove),
  output root, trigger word, caption format, tagger choice, **Build…** button.
- **Build…** opens a `DatasetWindow` (CTkToplevel, new file `sorter/dataset_window.py`, modelled on
  `duplicates_window.py`) holding the review grid.
- UI-free logic in `sorter/sorters/dataset_builder.py` (collect, warnings, caption post-processing,
  writing, manifest) and `sorter/core/captioner.py` (model loading/running). Testable without a window.

### Flow
1. **Index** the source folders with the existing `ImageIndex.scan` (incremental; gives size, pixel hash,
   dHash, thumbnail, metadata). Sorter output folders and `_duplicates_trash` are skipped as today.
2. **Group look-alikes** with `duplicate_finder.find_sets` (Normal strictness). In each set the keeper
   (existing `keeper_key`) starts ticked. Members within `PRETICK_DISTANCE` (2) of it start unticked with
   a "near-duplicate of #n" badge; members at distance 3–6 stay ticked with a "similar to #n" badge only
   (same rule as Find Duplicates: on this library, distance 3+ was always a different picture, and style
   sets are full of similar compositions). *(Builder-check call.)*
3. **Review grid** (thumbnails from the index, pages like Find Duplicates). Per image: tick box, warning
   badges, and its megapixels (of the crop if one is set).
   Click an image → side panel with a larger preview, the caption box (see step 5), **Crop…** (opens the
   existing `CropEditor` with the SDXL presets; the chosen rect is stored, the source untouched), and
   **Reject**. **Reject is the same as unticking**; the state is saved in the manifest so re-opening the
   dataset keeps it. No file is moved and nothing is remembered across datasets. *(Builder-check call.)*
   Keyboard: arrows move, Space toggles, C opens crop.
   - **Crops are cut at source resolution, not resized to the preset.** The preset only fixes the aspect
     ratio; trainers bucket by aspect ratio themselves. No AI upscaling at write time (it would load a
     second GPU model). `CropEditor` needs a mode that returns the rect instead of calling `save_crop`.
     *(Builder-check call.)*
   - **After a crop, the image is captioned again from the cropped pixels.** The cache key is the pixel
     hash of the cropped region (computed in memory). Watermark/text badges are recomputed from the new
     caption. If the user had edited the caption before cropping, the edit is kept and marked "may be
     stale — regenerate?". *(Builder-check call.)*
4. **Caption** — a **Caption kept images** button runs the captioner on a worker thread over ticked images
   that have no cached result, with a progress bar and Stop. Results appear in the grid as they arrive.
5. **Caption post-processing**, shown live in the side panel and editable:
   - Raw model output (tags and/or caption, per the caption format setting).
   - Style words stripped by the dataset's **style rules** (Prompt Scrubber format and engine).
   - The global `scrub_rules.txt` applied too: its rewrite and remove rules change the caption as they do
     for Civitai. **Its `(flag)` rules ("teen", "child", "schoolgirl", "kid", …) give the image a red
     "flagged word" badge and block writing**: Write dataset refuses (and lists the images) until each
     flagged caption is edited clean or the image is unticked. *(Decided with the user.)*
   - Trigger word prepended (`trigger, ` + rest).
   - Duplicate tags removed, whitespace/punctuation tidied (scrubber's `_tidy`).
   - If the user edits the final caption, the edit wins and is stored; a "reset to generated" link undoes it.
6. **Write dataset** — copies ticked images (cropped if a rect was set) into the output folder, writes the
   `.txt` beside each, writes the manifest. Rejected/unticked images are not copied. Re-writing an existing
   dataset folder asks first and replaces only files the manifest says it wrote.

### Warnings (badges; none of them auto-reject except near-duplicates starting unticked)
- **Near-duplicate** (from step 2).
- **Small**: under 0.85 megapixels after any crop (the trainer would upscale it into a ~1 MP SDXL
  bucket). Area, not short side: 832×1216 is a normal SDXL size. *(Builder-check call.)*
- **Watermark/text**: the generated caption or tags mention `watermark`, `signature`, `text`, `logo`,
  `artist name`, `web address` (list in the code, easy to extend). Prompts a crop.
- **Has metadata** (a generated image): informational, so the user can see the mix.

### Captioner
- Interface `Captioner.run(image) -> {"tags": [(tag, score|None)], "caption": str}` with two backends:
  - **PromptGen** (default, no download): the Florence model above, tasks `<GENERATE_TAGS>` and
    `<MORE_DETAILED_CAPTION>`. Model folder is a setting, defaulting to the ComfyUI `models\LLM` path.
  - **WD tagger** (optional, tags only, with scores): `SmilingWolf/wd-eva02-large-tagger-v3` ONNX +
    `selected_tags.csv`, run with onnxruntime CUDA. Not on disk: the first use shows the download size and
    asks; it is stored under `sorter/models/` (git-ignored). Threshold setting, default 0.35 general tags;
    rating/character tags dropped. When chosen, it replaces PromptGen's tags; captions still come from
    PromptGen.
- Loaded on the worker thread, once per run; **unloaded at the end** (`del`, `torch.cuda.empty_cache()`).
- Before loading, read free VRAM (`torch.cuda.mem_get_info`); if below ~2.5 GB, warn that ComfyUI may need
  to be closed and offer Continue (slower, spills to RAM) or Cancel.
- CPU fallback if CUDA is unavailable, with a "this will be slow" note.

### Caption format setting
- **Tags** (`trigger, 1girl, blonde hair, …`) — suits Illustrious/Pony-based training.
- **Sentence** (`trigger, a woman reclining on a bed …`).
- **Tags + sentence** (tags, then the sentence) — default.

### Style rules
- Per dataset, `<dataset>/style_rules.txt`, created from `sorter/style_rules.default.txt` on first build
  (same "user copy from a default" pattern as `scrub_rules.txt`). **Edit style rules** opens it in Notepad;
  the grid re-applies rules on save/refresh without re-running the model.
- Default list (to be grown by the user): `vintage`, `retro`, `illustration`, `painting`, `painted`,
  `pin-up`/`pinup`, `realistic`, `traditional media`, `art style`, `artistic`, `watercolor`, `oil painting`,
  `comic`, `poster`, regex for openings like `^an? (vintage )?(illustration|painting|drawing) (of|from) [^,]*?about`.

### Storage
- New tables in `image_index.db` (created if missing; old DBs keep working):
  - `captions(pixel_sha256, model, task, text, created, PRIMARY KEY(pixel_sha256, model, task))`
  - `tags(pixel_sha256, model, tag, score, PRIMARY KEY(pixel_sha256, model, tag))`
  Keyed by pixel hash so results survive moves/renames and identical copies share them. These are the raw
  model outputs; slice 2's library search reads them.
- Per dataset, `<output>/<dataset>/dataset.json` manifest: settings (trigger, format, tagger, models,
  thresholds), and per image: source path, pixel hash, crop rect + preset, output filename, raw tags,
  raw caption, final caption, `edited` flag. Re-opening a dataset name restores ticks, crops and edits
  from the manifest.

### Output folder
```
<output root>\<dataset name>\
    0001.png   0001.txt
    0002.png   0002.txt
    ...
    dataset.json
    style_rules.txt
```
- Files numbered in grid order; every file keeps its source format (no re-encode unless cropped; crops
  are written in the source's format, as `crop_tool.save_with_metadata` already does). Source metadata is not needed in training copies; stripping
  it is the builder's call.
- Output root defaults to a `LoRA_datasets` folder chosen once and remembered.

### Settings persisted
Last output root, caption format, tagger, WD threshold, PromptGen model folder — in the existing Sorter
settings file pattern.

### Errors
- Unreadable image: listed with a red badge, never stops the run.
- Model fails to load: message with the exception and the model path; nothing written.
- Caption fails on one image: that image shows "caption failed", others continue.
- Stop during captioning: finished results are kept in the cache.

### Testing
- Unit tests (no model): style/trigger/format post-processing, tag de-dup, warning detection from text,
  manifest round-trip, re-write only touching manifest files, cache tables created on an old DB.
- A fake `Captioner` for flow tests (index → groups → caption → write) on synthetic images.
- One real smoke test marked slow: PromptGen on 3 images from a real set, checks non-empty tags/caption
  and that VRAM returns near its starting value after unload.
- Visual check on a real set (David Wright folder): proof sheet of the grid and a sample of final captions.

### Release
Sorter **3.10.0**; CHANGELOG, version.py, VERSION.md, README (Dataset tab), ROADMAP (move "LoRA dataset
builder" idea #9 to done-in-part, add slice 2 to Next Up).

## Slice 2 (sketch, specified later)
- **Add from library**: a search panel in the Dataset window over `image_index.db` — folder, checkpoint,
  LoRA, prompt words (ROADMAP #3), reference folder of a generated image, and tags, with a TagGUI-like
  filter (`tag:red_lips AND NOT tag:hat`, `ckpt:realityBound`, `folder:pulp_motels`). Results grid →
  **Add to dataset**.
- A background **Tag library** job to fill the tags table for indexed images (WD tagger fast enough for
  the whole library; PromptGen ~2 s/image ≈ 3 h per 5k images).
- Investigate linking a generated image to the reference image it was made from (the workflow stores the
  loader folder; the index comes from a Random Number node at run time).

## Left to the builder
- Grid page size, thumbnail size and exact layout within the Find Duplicates look.
- Whether to strip metadata from copied training images.
- PromptGen generation parameters beyond num_beams 3 / max 512 tokens.
- Exact wording of warnings and buttons.
