# 📋 Sorter - Changelog

All notable changes to the Sorter project will be documented in this file.

## [3.11.0] - 2026-12-22 - Sort by Tag

### ✨ Added

- **🏷️ Sort by Tag** mode: sort a folder (subfolders included) by what is in the pictures. Choose **Framing**,
  **Pose**, **Setting**, **Hair Color** or **Medium** (from WD tagger tags), or **Shape** or **Size** (no tagging).
  - **Pictures are tagged once.** Tags are kept in `image_index.db`, so another sort of the same folder starts
    straight away. Stop keeps what is done; the next run continues from there.
  - **Preview before anything is touched**: every folder with its count, thumbnails with the tag and score, and
    a tick box per folder. The **Certainty** slider (15–60%) re-files everything at once, without re-tagging.
  - Pictures below the certainty go to **Unsure**, which opens in Triage with the four fullest folders as
    buckets. Unsure starts ticked when copying and unticked when moving.
  - **Never overwrites**: a taken name gets `_2`, `_3`, ...; a same-name `.txt` goes along. Copying again skips
    files that are already there. Every file is listed in `tag_sort_log.csv` in the output folder.
  - Free space is checked first. The default output is `tag_sorted` inside the source folder, and it is never
    read as a source.

### 🔧 Changed

- **Manual Sort (Triage) moves a picture's `.txt` with it.** Before, the `.txt` stayed behind. When two pictures
  share one `.txt`, it leaves with the last of them.
- Closing Sorter while Sort by Tag is writing finishes the current file first, so no cut-off picture is left.
- The WD tagger uses the GPU when it runs on its own. Before, it only did so when PromptGen had loaded first,
  and otherwise fell back to the CPU without saying so. A CPU run is now reported in the log.

### 🐛 Fixed

- When a file couldn't be copied or moved, every sort mode logged "cannot access local variable 'operation'"
  or a bare "Failed to copy file" instead of the real reason (disk full, file in use, ...).

## [3.10.0] - 2026-12-06 - Dataset Builder

### ✨ Added

- **📚 Dataset Builder** mode: turn one or more folders into a LoRA training folder
  (numbered images with a same-name `.txt` caption, plus `dataset.json`).
  - **Review grid** of every image with a tick box, megapixels and warning badges: near-duplicate
    (starts unticked), similar (stays ticked), small (under 0.85 MP after any crop), watermark/text
    (the caption mentions a watermark, signature, text, logo, artist name or web address), flag
    (a word from `scrub_rules.txt`), meta (a generated image). Arrow keys move, Space ticks, C crops.
  - **Crop…** opens the Manual Crop editor and stores the rectangle; the image is cut at source
    resolution (the preset only fixes the aspect ratio) and captioned again from the cropped pixels.
  - **Captions** from Florence-2 PromptGen (the model already on disk for ComfyUI, no download) on a
    worker thread, with Stop. Raw tags and sentence are cached in `image_index.db` by pixel hash, so
    re-opening a dataset costs nothing. Caption format: tags, sentence, or tags + sentence.
  - **Style rules** (`style_rules.txt`, copied into each dataset from `style_rules.default.txt`,
    **Edit style rules** opens it in Notepad) strip words like vintage / illustration / painting /
    pin-up so the style binds to the trigger word. Openings such as "A vintage pin-up illustration from
    the 1950s, featuring" and whole style sentences ("the overall style is reminiscent of the 1950s")
    go, style nouns become "image", and a tag a style rule touches is dropped whole. Then
    `scrub_rules.txt` is applied; a `(flag)` word gives the image a red badge and **Write dataset
    refuses until it is edited or unticked**.
  - **Trigger word** goes first. Edit any final caption by hand; the edit wins and is kept in the manifest.
  - **Write dataset** copies ticked images (no re-encode unless cropped), never touches the sources, and
    on a re-write replaces only the files its own manifest lists. It **refuses, writing nothing, when
    your own numbered files** (`0001.png`, `0002.txt`, ...) are in the dataset folder, and **asks first
    when ticked images have no caption** (listing them and how many failed) instead of writing the
    trigger word alone.
  - **Re-opening a dataset keeps its captions**: ticks, crops, edits and the model output come back
    (from the index cache, read without loading a model, and from `dataset.json`), so Write right
    away rewrites the same captions. A `.txt` edited in another program still wins; a BOM or a
    trailing newline from that editor doesn't count as an edit.
  - The dataset folder is never read as a source, even when the output folder is inside a source folder.
  - Optional **WD tagger** (`wd-eva02-large-tagger-v3`, ONNX) for tags with scores; it replaces
    PromptGen's tags. Tags are cached per threshold, so a new threshold re-tags.
- `CropEditor` has a confirm mode that hands back the rectangle instead of saving a crop.
- `ImageIndex` gained `captions` and `tags` tables (old databases are upgraded in place).

### Notes

- PromptGen needs `use_fast=False` for its processor: Sorter's tokenizers 0.19.1 cannot parse the fast
  `tokenizer.json`. The `flash_attn` import is patched out and attention is `sdpa`, fp16.
- **The WD tagger path is untested against the real model.** Nothing was downloaded during development,
  so the download, the ONNX session and the tag parsing have only run on fakes. The first use shows the
  download size and asks; treat that first run as the real test.
- Checked on a 20-image sample of a real 160-image set (David Wright pin-ups): trigger first, watermark
  badge where the caption mentions one, source files unchanged. With the first style rules 18 of 20
  captions kept broken phrases or style words ("A from the 1950s", "the background of the is"); with
  the shipped rules 0 of 20. Writing, re-opening and writing again left all 20 `.txt` files identical.
- **A dataset folder that already has a `style_rules.txt` keeps it** (it is only copied the first
  time). Delete that file in the dataset folder to get the new default rules on the next open.
- PromptGen loading no longer leaves the model on the GPU when its processor fails to load.
- PromptGen can contradict itself ("black dress ... completely nude"); look at captions before writing.

## [3.9.0] - 2026-12-05 - People mode for Sort by Color

### ✨ Added

- **🧍 People mode** checkbox on the Sort by Color tab (and a y/n prompt in the
  CLI). Skin is left out of the vote, so photos of people sort by their clothes
  and surroundings instead of nearly half landing in Brown. On a test set of 898
  photos of people, Brown went from 429 to 175; what stays in Brown is mostly
  warm-lit rooms, wood and brown clothing.
- In People mode, when the room wins:
  - **Close-ups in black go to Black.** If skin fills at least 35% of the frame
    and at least 15% of the rest is black, the image goes to Black.
  - **White vs Gray is judged on the room as a whole.** A soft-lit white wall
    (pixels just under the White level) is White. The cut-off is the White level
    slider minus 20%.
  - **Daylight tint on white walls** (pale bluish or warm near-whites) counts as
    White/Gray, not Blue or Cyan.
- The session log shows the skin share per image (`skin 34% | Gray 53%, Black
  18% -> Black`), and `color_info.txt` records `People Mode`.

### Notes

- People mode is off by default. With it off, results are identical to 3.8.1
  (checked on all 898 test images).
- Known misses: a close-up with a light outfit but dark hair or heavy black
  tattoos can go to Black. Warm wood floors and tan leather sometimes count as
  skin.

## [3.8.1] - 2026-11-22 - Version shown everywhere

### 🐛 Fixed

- **The window title bar said "Sorter 3.7.3"** even after updating, which made
  it look as if the new version hadn't launched. The title bar and the CLI
  banner now read the real version from `version.py`, like the header does.

## [3.8.0] - 2026-11-22 - Prompt Scrubber

### ✨ Added

- **Prompt Scrubber in Civitai Prep.** Before writing, prep rewrites words in
  the positive prompt that get images blocked on Civitai: Florence2 phrases
  like "teen girl" or "in her late teens, or early 20s", and names like
  "Audrey Hepburn". The rules are in `sorter/scrub_rules.txt`, one per line:
  `phrase => replacement`, `phrase => (remove)` or `phrase => (flag)`. Lines
  starting with `re:` are regex. Matching ignores case and only hits whole
  words, so "teen" never matches "canteen".
- **Flag list.** Words with no safe rewrite (child, kid, schoolgirl…) are left
  alone. Those images are listed, with the surrounding text, in
  `scrub_report.txt` in the output folder, along with every change made.
  Flagged images are still written.
- **🧽 Scrub prompts** checkbox (on by default) and **✏️ Edit rules** button
  (opens the rules in Notepad) on the Civitai Prep tab. The 🏷️ Civitai Prep
  option after a sort uses the same setting.
- Your rules file is created from `scrub_rules.default.txt` the first time and
  git ignores it, so `git pull` never overwrites your edits.
- CLI: `--no-scrub` and `--rules PATH`.

### 🐛 Fixed

- The window header and startup log line showed "Sorter 3.5.0"; they now read
  the real version.

## [3.7.3] - 2026-11-14 - Triage and crop quality of life

### 🐛 Fixed

- **Cropping in Triage no longer skips past an unsorted image.** Enter saves
  the crop and stays until you pick a bucket (1-4 or Del), which moves on as
  usual. Images that already have a bucket still move on at Enter, and the
  Manual Crop window is unchanged.

### ✨ Added

- **Output folder for Manual Sort and Manual Crop.** Each tab has an optional
  Output folder field. Blank keeps the old behaviour (bucket folders and
  `cropped__<size>/` inside the image folder).
- **Favourite crop sizes.** ☆ next to the size menu (or S) stars the current
  size. Starred sizes head the menu; Tab and Shift+Tab cycle only through them
  while you're on one. Saved in `sorter/crop_favorites.json`.

## [3.7.2] - 2026-11-14 - Comparison images

### 🐛 Fixed

- **Sort by Checkpoint follows the checkpoint that actually ran.** A
  checkpoint-comparison workflow saves every image under one model's name
  (e.g. `artaixRealismSDXL_v30_…`); each image now goes to the folder of the
  checkpoint that fed its sampler (e.g. `midnight_v50`). When the filename and
  the sampler agree, the folder name is unchanged. About 2% of a 1,500-image
  sample moves.

## [3.7.1] - 2026-11-14 - Cleanup 🧹

### 🐛 Fixed

- **Extract face crop puts the face above the middle.** The eye-line bias
  had the wrong sign, so faces landed about 58% of the way down the crop;
  they now sit at 42%, with the eyes near the upper third
- **Manual Crop** (from the 3.6 code review):
  - A multi-line AI upscale error no longer breaks the `_crop_info.txt` line
  - A CMYK or 16-bit source's colour profile is no longer copied onto the
    RGB crop (it would mis-colour it)
  - The editor lists models from the AI Upscale tab's models folder, and the
    badge says "resize" when no model is chosen
  - F says when face detection isn't installed instead of "No face found"
  - A failed save is logged once, not twice
  - Enter on an image that can't be opened shows that error, not
    "Still loading…"
  - 0 / Clear in crop mode clears the bucket without resetting the framing
  - Clicking close repeatedly while crops are saving no longer piles up retries
  - Shift+arrow while an image is still loading no longer jumps to the next image
  - The Custom… size dialog takes keyboard focus (now covered by a test)
- **Find Duplicates:**
  - The page counter no longer shows "3 / 2" after "Not duplicates" empties
    the last page
  - The scan shows time remaining, and trashing shows "Moving… n / total"
  - `$RECYCLE.BIN` and `System Volume Information` are skipped when you scan
    a drive root
  - Folders on an unplugged drive no longer show up as phantom duplicate sets
  - No more "DecompressionBombWarning" lines for very large images
- **Tests:** running plain `pytest` from the repo root works (a `pytest.ini`
  keeps it to `tests/`); the checkpoint test file loads again

- **Sort by Checkpoint no longer files images under a piece of the
  filename.** A name like `ComfyUI_00013_.png` or `post_sampler_00007_.png`
  used to become a folder called `00013` or `sampler` — about 15% of a
  1,786-image sample. The filename now counts only when it names a
  checkpoint that is in the workflow; otherwise the checkpoint is the one
  whose model actually feeds the base sampler (traced through LoRA loaders,
  guiders and pipe nodes). Checkpoint names held by Image Saver's loader and
  `easy ckptNames` are now read too. On the same sample: 0 wrong folders
  (was 266); images whose filename already named the model keep the same
  folder.

## [3.7.0] - 2026-10-24 - "Find Duplicates" 🔍

Design and plan: [docs/superpowers/specs/2026-10-24-duplicate-finder-design.md](../docs/superpowers/specs/2026-10-24-duplicate-finder-design.md).

### 🎉 New: Find Duplicates mode

- **Pick the folders** to scan (remembered); duplicates are matched across
  all of them. Sorter's own `cropped__`, `upscaled__` and `civitai_ready`
  folders are left out
- **Certain** sets — identical bytes or identical pixels with different
  metadata — are handled in bulk after a spot-check
- **Probable** sets — look-alikes, including the same picture at 2×/3×/4×
  like a `post_sampler` image and its upscale — come in pages of 15,
  closest first, pre-ticked when very close. Untick, click another
  thumbnail to keep it instead, or mark "Not duplicates" (remembered)
- **Keeper**: never a copy in a REJECT folder (unless every copy is there),
  then most pixels, then a copy in a "posted" folder (the nearest
  posted/unposted folder decides), then the copy carrying the
  prompt/workflow, then the bigger file, then the older one. The Certain
  confirmation lists which folders the extras come from
- **Safe with junctions/symlinks**: they aren't followed, and a file is never
  treated as a duplicate of itself
- **The trash stays put**: Checkpoint sort, Flatten, Filename cleanup,
  Generate Metadata, Civitai Prep and AI Upscale all skip `_duplicates_trash`
- **Restorable**: extras (and their `.txt`/`.json`) move to
  `_duplicates_trash` inside the scanned folder, logged; Restore all puts
  them back, Empty deletes them for good after a confirmation
- **Fast re-scans**: a SQLite index (`sorter/image_index.db`) remembers
  every file's hashes and a thumbnail; only new or changed files are read.
  The same index will power the planned Source Finder

### ⚡ Faster start-up

- ultralytics/torch now load only when face detection is used: importing
  the GUI went from 2.7 s to 0.5 s (and scan workers stay small)

## [3.6.3] - 2026-10-20 - Sampler label + docs

- **Civitai Prep labels `er_sde` as "ER SDE"** (Karras/Exponential appended
  like the other samplers). Krea2 images used to say `Sampler: er_sde_beta`.
  Civitai has no ER SDE in its own list, so it shows as plain text either way.
  Tests: `tests/test_civitai_sampler_name.py`
- README, ROADMAP and VERSION brought up to date with 3.6.x

## [3.6.2] - 2026-10-20 - "Custom Sampler Tracing" 🧭

### 🐛 Fixed: empty prompt for custom-sampler workflows

Workflows built on `SamplerCustomAdvanced` (KREA2, Flux and friends) came out
of Civitai Prep and the .txt reports with **no prompt and no settings**, and
the seed was whichever `RandomNoise` node happened to come first. Workflow
tracing only knew `KSampler`/`KSamplerAdvanced`; it now also follows the
custom-sampler family to the nodes that hold each setting:

- **Prompt**: guider → `CLIPTextEncode` → text, including text linked from
  `PrimitiveStringMultiline` and other string nodes. Guiders: `CFGGuider`
  (positive/negative), `BasicGuider` (one conditioning, no negative),
  `DualCFGGuider` (cond1 + negative); `SamplerCustom` (non-advanced) holds its
  conditioning itself
- **Steps / scheduler / denoise** from `BasicScheduler` (through `SplitSigmas`);
  `KarrasScheduler`/`ExponentialScheduler`/`BetaSamplingScheduler` report
  their curve name
- **Sampler** from `KSamplerSelect`, **seed** from `RandomNoise.noise_seed`,
  **CFG** from `CFGGuider` (`cfg_conds` for `DualCFGGuider`)
- **Base pass wins** as before: a latent-upscale pass (denoise < 1) or a run on
  the low half of `SplitSigmas` counts as a later pass, not the base

### 🐛 Fixed: zeroed negative showed the positive prompt

A `ConditioningZeroOut` negative (the usual "no negative" for distilled
models) was traced through to the positive's encoder, so the negative prompt
repeated the positive. It is now empty, for KSampler workflows too.

KSampler workflows are otherwise unchanged: re-traced all 6,242 KSampler
PNGs in the ComfyUI output folder with identical results; all 24
custom-sampler PNGs now trace. Tests: `tests/test_workflow_trace.py`.

## [3.6.1] - 2026-10-20 - Manual Crop follow-ups

- **Tab / Shift+Tab** step through the sizes while cropping, staying in
  the same orientation (portraits tallest → squarest, then the squares;
  landscapes widest → squarest). The frame keeps its centre
- **O** flips the current size portrait ↔ landscape (added as a Custom
  size when the flipped one isn't a preset)
- **9 more portrait sizes**: 3:4 1152×1536, 2:3 1024×1536, 5:7 1080×1512,
  11:14 1100×1400, A4 1086×1536, and SDXL hi-res 1344×1728, 1248×1824,
  1152×2016, 960×2304. The size list is now grouped Square → Portrait →
  Landscape
- **Click the ✂ badge** on a thumbnail to open Explorer on that image's
  latest crop
- **Holding → no longer queues up**: images you skip past aren't loaded,
  so the one you stop on appears straight away

## [3.6.0] - 2026-10-04 - "Manual Crop" ✂️

Design and plan: [docs/superpowers/specs/2026-10-04-manual-crop-design.md](../docs/superpowers/specs/2026-10-04-manual-crop-design.md).

### 🎉 New: Manual Crop

- **Fixed frame, floating image** — the frame stays put at the preset's exact
  shape; drag the image under it and scroll to zoom (around the cursor).
  Outside the frame is dimmed, with a rule-of-thirds grid inside
- **Inside Triage**: press **C** in the full-size viewer to crop while you
  sort. Bucket keys keep working; ←/→ still navigate
- **Manual Crop mode** in the main menu for cropping alone (no buckets)
- **Keys**: Enter = save & next, Shift+Enter = save & stay (another size of
  the same image), Shift+arrows nudge (Ctrl+Shift for big steps), +/− zoom,
  F = snap to face, R = reset
- **Exact-size presets**: Extract's sizes plus the SDXL training buckets
  (896×1152, 832×1216, 768×1344, 640×1536 and their landscape twins) and Custom
- **Starts on the face** (your face_yolov8m model, Portrait framing, eyes
  toward the upper third); largest centred frame when there's no face
- **Resolution badge**: green = native pixels, amber = 1–2× enlarging,
  red = over 2× (will be soft — a warning, never a block)
- **AI upscale when needed**: enlarging uses your ComfyUI upscale model on
  just the cropped region (plain resize if it's off or fails)
- **Saves a copy, never touches the original**: `cropped__<W>x<H>/` next to
  the source, same format, with PNG text chunks (prompt/workflow/parameters),
  EXIF and colour profile carried over — Civitai Prep still reads them.
  EXIF-rotated photos are cropped as shown. `_crop_info.txt` logs each crop
- Gallery thumbnails show a ✂ badge with the crop count

### ⚡ Smooth on big screens

Panning moves an already-drawn image instead of redrawing the canvas: about
0.03 ms per drag step on a 2045×1309 canvas, versus ~30 ms for a full redraw.
Images load and save on background threads, and the next image is preloaded.

## [3.5.0] - 2026-09-26 - "AI Upscale" 🔍

Full plan, measurements and the evaluation of nextgenUp and RAIV:
[docs/UPSCALING_PLAN.md](../docs/UPSCALING_PLAN.md).

### 🎉 New: AI Upscale mode (GUI + CLI option 6)

- Runs **any model in ComfyUI's `upscale_models` folder**, through spandrel —
  the same loader ComfyUI uses — so ESRGAN, SPAN, DAT, HAT, SwinIR and the
  rest work unchanged. All 9 local models verified
- CUDA fp16 where the model supports it; torch loads lazily, so GUI
  start-up is unaffected
- **Target long edge** (2048 / 3072 / 4096 / custom) instead of a fixed
  multiplier: upscales only as far as needed, lands exactly on the target,
  and copies images already at or above it unchanged
- **Content presets** — General, Photo, Illustration/anime, Fast — each with
  an ordered fallback list, plus an override for a specific model
- A second AI pass runs only when a real factor (≥ 2×) remains
- **Preserves PNG metadata** (ComfyUI prompt/workflow, A1111 parameters) and
  copies `.txt` sidecars, so Civitai Prep still works on upscaled generations
- PNG or JPG q95 output; `upscaled__<size>px_<model>/` folders with an
  `_upscale_info.txt` manifest

### ⚡ VRAM-aware tiling (a Windows-specific trap)

On Windows the NVIDIA driver moves an oversized tile into shared system RAM
**instead of raising out-of-memory** — no error, just a job running 2–3×
slower. Reacting to out-of-memory never fires, so the tile is chosen up front:
two small probe tiles measure this model's real memory cost, which is
compared against VRAM free at that moment.

- With another app holding 4.5 GB (e.g. ComfyUI): a fixed 512 px tile took
  **19.4 s**; auto-tiling picks 256 px and takes **9.3 s**
- Budget is 40 % of free VRAM, because spilling began at ~59 %. A smaller
  tile costs ~2 %; a spilling one costs ~2×

### 🎯 Extract: AI upscale when needed

Addresses the 3.4 finding that 95 % of Portrait face crops on ~150 DPI
magazine scans were widened for lack of pixels.

- Upscales **only** crops that would otherwise be widened (or centre crops
  that would be stretched), and **only the region around the face** plus a
  24 px margin — about 15× less work than upscaling the page
- 21 real magazine pages at Portrait 1024: widened crops **18/19 → 5/19**
  genuinely too small, with 15 crops AI-upscaled
- **False detections held back.** Honoring the framing made the detector's
  mistakes visible — the crop zoomed into a hand and into toy figurines.
  Confidence separated them cleanly (real 0.75–0.87, false 0.39–0.46);
  size did not. AI zoom requires confidence ≥ 0.6; weaker detections keep
  the previous wide framing and are reported separately
- Folder suffix `+ai`; the manifest records the model and AI-upscaled count

### 🛠️ Other

- `spandrel` added to `requirements.txt`, with CUDA torch install notes
- CLI menu renumbered: 6 AI Upscale, 7 Civitai Prep, 8 Session Logs

---

## [3.4.3] - 2026-09-09 - "VAE Attachment & Launcher" 🎛️

### 🔍 Why VAEs never auto-detect — answered from Civitai's source

Civitai's `get_image_resources.sql` classifies `vae` as a **component role**:
*"real role words that are never the resource an image was made WITH"*. This
was added deliberately (FD 69881) because a VAE bundled beside many
checkpoints resolves to every version hosting it, crediting images to a
stranger's model. Three independent filters drop a VAE arriving by hash:

- `WHERE irh.name != 'vae'` — kills our `Hashes: {"vae": ...}` entry by key
- role allowlist (`resource_roles`) excludes `vae`
- matched file type in `('VAE', 'Text Encoder', 'CLIPVision', ...)` is rejected

So no amount of hash accuracy could ever have worked. **One path bypasses all
three**: a `civitaiResources` entry carrying `modelVersionId`, which resolves
directly and never joins on hash.

- That branch reads an entry's `type` as its `name`, and the merge drops any
  row named exactly `vae` — so component types are now **omitted** from the
  entry, letting it survive on `modelVersionId` alone
- Confirms AIR is never read by this pipeline; `modelVersionId` (added in
  3.4.2) is the field that actually attaches a resource

### 🎛️ One-click GUI launcher

- `run_gui.bat` rewritten: locates the interpreter **by capability**, probing
  candidates for `customtkinter`/`Pillow` rather than trusting a name. This
  matters — `py -3` follows the launcher default (Python 3.13 here) which
  lacks the packages, while `python` is 3.11 and has them
- No hardcoded install path, runs from its own folder however it's invoked,
  offers to install missing requirements, and only pauses on failure
- New `Create Desktop Shortcut.bat` makes a real Desktop shortcut

---

## [3.4.2] - 2026-09-05 - "Resource Identification Fixes" 🔧

Found while investigating why VAEs never appear in Civitai's Resources panel.
The VAE data was correct all along — but two other bugs were corrupting what
got embedded.

### 🐛 Upscalers and detectors were being written as the checkpoint

`model_name` is a *generic* ComfyUI input key: `UpscaleModelLoader`,
`SAMLoader`, `UltralyticsDetectorProvider` and `easy hiresFix` all use it.
Every one of those was collected as a checkpoint candidate, and whichever
resolved first won — so images were frequently stamped with
`Model: 4x-UltraSharp` instead of the real checkpoint.

- Generic keys (`model_name`, `checkpoint`, `base_model`) now only count when
  the node is a genuine checkpoint/UNet loader; `ckpt_name` and `unet_name`
  are still accepted anywhere
- Known non-checkpoint node classes are excluded outright
- Filename-derived checkpoint hints that are junk (e.g. `00004` grabbed from
  a sequence number) are ignored
- Regression: 60/60 real images resolve the correct checkpoint, 0 false hits

### 🐛 One network blip silently disabled enrichment for a whole run

A single API timeout set an `offline` flag permanently, so every resource
afterwards got hashes but no `Civitai resources` entry — the strongest
matching signal — with only one warning line to show for it.

- API requests now retry transient failures (timeouts, 429/5xx) with backoff
- The offline flag only trips after 5 *consecutive* failures; a success
  resets the counter
- A run summary reports how many lookups failed and that re-running will
  complete them

### 🔧 Stronger resource entries

`Civitai resources` entries now carry `modelVersionId`, `type` **and** `air`
together instead of AIR alone, since different parsers key off different
fields and VAEs appear to be matched least reliably by AIR.

---

## [3.4.1] - 2026-08-30 - "Traceable Extractions" 🏷️

### 🔍 Output now records how it was made

Comparing extraction settings meant guessing which folder came from which
run. Output is now self-documenting:

- **Folder names carry the crop settings**, e.g.
  `Playboy_USA_-_1965-12__1024x1024_face-portrait`,
  `..._512x512_face-portrait`, `..._1024x1024_face-close-up+up`,
  `..._pdf-raw`. Re-running the same source with different settings puts the
  results side by side instead of colliding
- Suffix is added only when it carries information (no crop = no suffix;
  PDF mode shown only when it isn't the default)
- **`_extraction_info.txt` manifest** written into each folder with the full
  record: source file and path, timestamp, min size, crop size and mode,
  framing preset in both label and face-heights, upscaling allowance, face
  detection backend, PDF mode — plus results: images written, pages
  restitched, face crops, and how many were framing-limited
- Filenames stay short and sequential (Windows path lengths matter)

---

## [3.4.0] - 2026-08-15 - "Page Stitching & Honest Framing" 📄

### 🐛 Fixed: pages extracted as horizontal halves

Large, high-resolution scans (magazines especially) frequently store **each
page as several image XObjects placed edge-to-edge** — e.g. a top strip at
y 0→396 and a bottom strip at y 396→792. `page.get_images()` returns those
separately, so extraction produced half-pages, and face crops near the seam
were cut in two.

- New **auto-stitch** PDF mode (now the default) reads each image's placement
  rectangle, groups pieces that tile edge-to-edge, and reassembles them at
  native resolution
- Only merges when the pieces cleanly cover their bounding box (within 2%),
  so genuinely separate photos that merely touch are never combined
- Handles vertical strips, horizontal strips and grids; falls back to
  per-image extraction whenever a group doesn't tile cleanly
- Two other modes selectable: **Raw embedded images** (previous behaviour)
  and **Render whole page** (rasterize at a chosen DPI)
- Verified on a real 304-page magazine PDF: 12 strips → 6 whole pages at
  1183×1632, seam invisible

### 🖼️ Face framing is now legible — and honest

- `face_zoom` (crop height measured in face-heights) was accurate but
  opaque. Replaced in both UIs with named presets: **Close-up / Portrait
  (head & shoulders) / Upper body / Half body / Wide**
- **Discovered while testing**: on low-DPI sources the v3.3 no-upscale guard
  silently overrode the framing setting. A 194px face on a 1183×1632 scan
  needs 3.76x enlargement for a close-up at 1024×1024, so four of five
  presets collapsed to an identical crop — correct behaviour, but
  indistinguishable from a broken control
- The extractor now **reports** it: `18/19 face crops (95%) were framed
  wider than requested — the source lacks the resolution...`, with concrete
  suggestions
- New **Allow upscaling** option for when tight framing matters more than
  sharpness. Measured on magazine scans: 1024 crop = 95% clamped,
  512 crop = 68%, 1024 with upscaling = 32%
- `process_paths()` returns `face_crops` and `framing_clamped` counts

---

## [3.3.0] - 2026-08-07 - "YOLO Face Crop" 🎯

### 🎉 Face-Centered Crop Now Actually Works

#### 🎯 Multi-Backend Face Detection
- **Root cause of the long-standing "mediapipe doesn't work" issue**: mediapipe 0.10.x **removed** the legacy `mp.solutions` API this code targeted — `mp.solutions.face_detection` raises `AttributeError` no matter how many times you reinstall. The replacement Tasks API also requires a separate model download.
- New `FaceDetector` class picks the best available backend automatically:
  1. **YOLO** (`ultralytics` + a `face_yolov8*.pt` model) — best on angled, partial and stylized faces, GPU-accelerated. Auto-discovers `models/ultralytics/bbox/face_yolov8m.pt`, which most ComfyUI users already have for FaceDetailer
  2. **OpenCV Haar cascade** — bundled with opencv, no download, frontal faces only
  3. **Center crop** — final fallback
- The chosen backend is logged, so results are always explainable
- Multi-face images report the count and the confidence of the face used

#### 🖼️ Framing Quality Fix
- Face crops are **never upscaled past native resolution**. Previously a small face (group shots, full-body at distance) could demand ~7x enlargement to hit the 2.2x-face-height framing, producing soft, over-zoomed crops
- A small face now yields a wider *sharp* crop instead of a tight blurry one — measured across test generations, faces land at 31–45% of frame height with zero upscaling
- Crop is biased slightly above face centre so eyes sit nearer the upper third
- New **Face zoom** control (GUI entry + CLI prompt, default 2.2 = head and shoulders; lower is tighter)

### 🛠️ Other Changes
- `requirements.txt`: `mediapipe` replaced with `ultralytics` (optional; Haar fallback needs nothing)
- Verified end to end: a real `.cbr` extracted to 469 face-centered images, all exactly 1024×1024

---

## [3.2.0] - 2026-08-03 - "Universal Archives & Chained Prep" 📚

### 🎉 New Features

#### 📚 Universal Archive Support (Extract Images)
- **Magic-byte format detection** — the real container type is read from the file's bytes, not its extension. Mislabeled files (a ZIP named `.cbr`, a RAR named `.cbz`) now extract correctly instead of failing, which is extremely common for scanned books and comics
- **New formats**: `.cb7` / `.7z` (via `py7zr`), `.cbt` / `.tar`, plus bare `.zip` / `.rar` — many "books" are shared as plain archives
- **RAR backend auto-detection**: probes PATH, then 7-Zip, WinRAR, **PeaZip** (bundled `res\bin\7z` and `res\bin\unrar`), and NanaZip install locations. When no tool exists, the log says exactly what to install instead of failing silently
- Misnamed *documents* reroute too — a PDF or MOBI with an archive extension is detected and sent to the right handler
- Archive entries are extracted in sorted order so page sequence is preserved
- Fixed: two sources with the same stem in one batch (`comic.cbz` + `comic.cbr`) no longer overwrite each other's output folder

#### 🏷️ Civitai Prep Chained to Sorting
- **Sort by Checkpoint**, **Sort by LoRA Stack**, and **Sort by Color** each gained a "🏷️ Civitai Prep" checkbox — sort and embed resource hashes in one operation
- Runs **recursively and in place** across the sorted output tree, so folder structure is preserved and no duplicate copies are created
- CLI equivalents prompt "Run Civitai Prep on sorted output?" after checkpoint and color sorts
- `CivitaiPrep.process_folder()` gained a `recursive` parameter (implies in-place)

### 🛠️ Other Changes
- New dependency: `py7zr` (7z/CB7 support)
- `requirements.txt` notes that RAR support needs an external tool (7-Zip / PeaZip / WinRAR)

---

## [3.1.0] - 2026-08-01 - "Civitai Prep" 🏷️

### 🎉 Major New Feature

#### 🏷️ Civitai Prep (new mode, GUI + CLI)
- Rewrites PNGs with an A1111/Civitai-style `parameters` chunk so **Civitai auto-detects every resource on upload**: checkpoint, LoRAs (with weights), VAE, and embeddings
- Resolves workflow resource names to local model files (exact/stem/fuzzy/prefix matching across nested model folders), computes **AutoV2 hashes** with a persistent cache — each file hashed once, ever
- Optional **Civitai API enrichment** (public `by-hash` endpoint, no key): adds model/version names and AIR identifiers via `Civitai resources` entries; results cached as `.civitai.info` sidecars shared with ComfyUI-Image-Saver; misses negative-cached; degrades gracefully offline
- Primary-checkpoint selection is refiner-aware and filename-hinted — dual-loader workflows pick the model that actually generated the image
- Safe by default: copies into `civitai_ready/` (originals untouched); in-place rewrite and workflow-JSON stripping are opt-in

#### 🧠 Link-Aware Metadata Extraction (shared engine upgrade)
- New `WorkflowTrace` class in `core/metadata_engine.py`, used by Civitai Prep **and** the .txt metadata reports
- Follows ComfyUI node links (`[node_id, slot]`) through selector, primitive, pipe (`easy pipeIn/Out`), and `StringConcatenate` nodes to the literal values
- Prompts traced from the base sampler's own conditioning inputs — supports `CLIPTextEncodeSDXL+`/refiner encoders, keeps positive/negative branches separate, and scores base passes over refiner passes (no more refiner boilerplate in reports)
- **Runtime prompt merging**: prompts from the image's existing `parameters` chunk (where Florence2 captions / wildcard text actually live) are merged with workflow-traced template text
- Sampling parameters and seeds fully dereferenced — no more raw `['1029', 0]` links or refiner steps in .txt reports

---

## [3.0.0] - 2026-07-12 - "Extract, Triage & Color Engine" 🎨

### 🎉 Major New Features

#### 📦 Extract Images (new mode)
- Extract images from **PDF, EPUB, MOBI/AZW3, CBR, CBZ** files — single file, multi-select, or whole directory
- Minimum-dimension filtering with per-source subfolders and optional folder prefix
- **13 auto-crop presets** covering SDXL training sizes (512/768/1024), social (1:1, 4:5, 9:16), landscape (16:9), classic (4:3, 3:2), ultrawide (21:9), plus custom dimensions
- **Face-centered cropping** via MediaPipe (largest face, padded framing) with automatic center-crop fallback
- Optional **chain to sort**: run Checkpoint / Color / Flatten on the extracted output in one step
- Supersedes the standalone `ImageExtractor/` tool (now deprecated)

#### 🖼️ Manual Sort — Visual Triage (new mode)
- Paginated thumbnail gallery with background loading (handles 1000+ images)
- Full-size viewer: **←/→** navigate, **1-4** assign bucket + auto-advance, **0** clear, **Del** = Trash, **Esc** back to gallery
- Up to 3 custom-named buckets plus an always-present **Trash** bucket
- Colored borders + live per-bucket counts; Execute moves images into labeled subfolders
- Unassigned images stay in place — triage across multiple sittings safely

#### 🌈 Sort by Color — engine rewrite
- Replaced RGB-swatch-distance matching with **HSV pixel voting**: every pixel is bucketed by hue/saturation/value rules, the image takes the plurality color
- **Chromatic priority**: black/white/gray only win when they exceed a *Neutral dominance* share — a subject on a dark background now sorts by the subject's color
- Dark saturated colors (navy, deep red) now classify correctly instead of falling into Black
- New **Cyan** category; smarter Brown/Pink rules
- Four intuitive tuning sliders: **Black level**, **White level**, **Color purity**, **Neutral dominance** (replaces the old "dark threshold")
- Per-image vote breakdown logged (e.g. `Black 54%, Red 31% → Red`) so results are explainable

### 🛠️ Other Changes
- New dependencies: `PyMuPDF`, `rarfile` (extraction); `mediapipe`, `numpy` (optional, face crop)
- New modules: `sorters/image_extractor.py`, `sorters/manual_sorter.py`
- CLI menu expanded to include Extract Images

---

## [2.4.0] - 2024-12-13 - "Metadata Preservation Update" 🗂️

### 🔥 Major Enhancement

#### 📄 Automatic Metadata File Preservation
- **ENHANCED FILE OPERATIONS**: All sorters now automatically move `.txt` metadata files with PNG images
- **Smart Detection**: Automatically finds and handles associated metadata files
- **No More Orphaned Files**: Flatten mode no longer leaves metadata behind in empty folders
- **Comprehensive Logging**: All metadata file operations are tracked and logged
- **Backward Compatible**: All existing functionality preserved while adding metadata support

**Problem Solved**: Previously when running "Flatten" on a folder that had been sorted by base model, it would leave empty folders with just metadata files instead of moving both the images AND their metadata together.

**Technical Implementation**:
- New `FileOperationsHandler` class in `core/file_operations.py`
- Enhanced error handling and progress reporting
- Updated all sorters: Checkpoint, LoRA Stack, Search, Color, and Flatten
- Metadata files detected by `.txt` extension matching PNG basename

### 🛠️ What Changed
- **All file move/copy operations** now include associated metadata files
- **Empty folder cleanup** now works properly after flattening sorted folders  
- **Enhanced logging** shows both image and metadata file operations
- **No breaking changes** - all existing features work exactly the same

---

## [2.3.0] - 2025-10-08 - "Workflow Enhancement Update" ✨

### 🎉 Major New Features

#### 🧬 LoRA Stack Sorting
- **NEW SORTING MODE**: "Sort by LoRA Stack"
- Groups images by **identical LoRA combinations** only
- Ignores checkpoints, VAEs, and CLIP strength variations
- Perfect for finding images with the same style effects
- **Windows Path Optimization**: Smart folder naming with MD5 hashing for long names
- **Metadata Caching**: Optimized performance to avoid double-extraction
- **Cross-Platform Support**: Works on Windows, macOS, and Linux

**Use Case**: Find all images that use the same combination of LoRAs regardless of which checkpoint was used.

#### 📄 Metadata-Only Generation
- **NEW MODE**: "Generate Metadata"
- Extract comprehensive metadata **without moving or organizing files**
- Creates detailed .txt files alongside original images
- **Non-Disruptive**: Perfect for analysis without changing file structure
- **Batch Processing**: Handles large collections with progress tracking
- **Comprehensive Data**: Includes checkpoints, LoRAs, prompts, settings, and technical details

**Use Case**: Catalog your existing collection or analyze workflow patterns without reorganizing files.

#### 📁 Auto-Open Output Folder
- **NEW UI FEATURE**: "📁 Open Output Folder" button
- Automatically appears after **every successful operation**
- **Cross-Platform**: Uses native file managers (Explorer, Finder, etc.)
- **Smart Detection**: Only shows when output directory exists
- **Instant Access**: One-click access to your organized results

**Use Case**: Immediately view and work with your sorted images without manual navigation.

### 🛠️ Technical Improvements

#### Performance Enhancements
- **Metadata Caching**: Eliminated redundant metadata extraction during LoRA sorting
- **Path Optimization**: Resolved Windows 260-character path limit issues
- **Memory Efficiency**: Improved handling of large image collections

#### Error Handling
- **Robust Path Handling**: Windows path length limitations automatically handled
- **File Existence Checks**: Prevents processing of missing files from partial runs
- **Detailed Error Logging**: Enhanced debugging information for troubleshooting

#### Code Architecture
- **New Sorter Module**: `lora_stack_sorter.py` - Dedicated LoRA stack processing
- **Enhanced Metadata Generator**: Extended for standalone metadata extraction
- **Cross-Platform File Operations**: Unified folder opening across all OS platforms

### 🎯 User Experience Improvements
- **Enhanced GUI**: New dropdown options with clear descriptions
- **Better Progress Tracking**: Real-time updates for all new operations
- **Comprehensive Logging**: Detailed operation summaries for all new features
- **Smart Validation**: Prevents common user errors with better input validation

---

## [2.2.0] - Previous Release
### Features
- Sort by Base Checkpoint
- Search & Sort by Metadata  
- Color-based sorting
- Image flattening
- Session logs

---

## 🚀 What's Next?

### Planned Features
- **Integration with Builder Suite**: Connect LoRA analysis with HTML dashboards
- **Advanced LoRA Analytics**: Statistics on LoRA usage patterns
- **Batch Metadata Export**: JSON/CSV export options for large-scale analysis
- **Custom LoRA Stack Filters**: Advanced filtering and search within LoRA groups

### Feedback Welcome!
Found the new features useful? Have suggestions for improvements? Let us know!

---

## 📊 Version Summary

| Version | Release Date | Key Features |
|---------|-------------|--------------|
| **2.3.0** | 2025-10-08 | 🧬 LoRA Stack Sorting, 📄 Metadata-Only Mode, 📁 Auto-Open Folder |
| 2.0.0 | Previous | Base functionality, Checkpoint sorting, Color sorting |

---

*This changelog follows [Keep a Changelog](https://keepachangelog.com/) format.*