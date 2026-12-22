# Sort by Tag — design (2026-12-22)

Status: approach and design approved by the user in chat on 2026-12-22. Items marked *(my call)* were
filled in afterwards.

## Why
Sort by Color is the only sort that works on an image without generation data, and most of the library has
none (about 95% of the 15,357 indexed files). The user wants more ways to sort, using the tags and metadata
the Sorter already collects. Read as: pulling reference and LoRA sets out of a large extracted collection
(77,455 images under `G:\sdxl_collection\sdxl_reference_collection`).

Source of ideas: the "Image classification and discovery" brief. The brief assumes a sidecar per image.
Only 75 of those 77,455 images have one, so this builds on `image_index.db` instead: tags there are keyed by
pixel hash and survive moves and renames.

## Goals
- Sort a folder into subfolders by **what is in the picture** (tag groups) or by **shape or size**.
- See the result (counts and thumbnails) before any file is copied or moved.
- Put weak matches in **Unsure** instead of guessing, and make that folder easy to finish by hand.
- Tag each picture once; later sorts of the same pictures need no model.

## Non-goals
- A search or browse view. The output is folders, like every other Sorter mode.
- Writing tags into images or creating sidecars.
- CLI support, renaming, and chaining to Civitai Prep in slice 1.
- Mood, era, look-alike grouping, text and open-space detection: each needs a new model. Later.

## Anti-goals
- Moving or copying anything before the user confirms the preview.
- Overwriting a file or a `.txt` in the output folder.
- Running the tagger on the CPU without saying so.
- Downloading the model without asking.

## Approaches
- **A. Preview, then folders, on top of the index (approved).** Reuses the scan, the tag cache and the thumbnails.
- B. Straight to folders, like Sort by Color. Less to build, but tags leave many images uncertain, and the
  user would only find out after thousands of copies.
- C. The brief's query interface (filters plus ranking). The most powerful, but a new kind of screen, and
  its ranking half needs new models. Slice 2's rules cover the filter half.

## Measured (2026-12-22, RTX 4060 8 GB)
- WD tagger on the GPU: **0.11 s per image** (80 images); loading and preparing an image adds about 0.03 s.
- **Run on its own, the tagger falls back to the CPU**: onnxruntime can't find the CUDA/cuDNN DLLs, prints an
  error, and carries on. Importing torch first fixes it (verified: `CUDAExecutionProvider` active). The
  Dataset Builder is *not* affected, because it loads PromptGen, and so torch, before the tagger.
- Past Dataset Builder runs show about 8.6 s between a caption and the next image's tags, against 0.12 s when
  re-measured. Cause not established (low graphics memory while ComfyUI was open is one possibility).
- Strongest tag in the group, 80 random images, by minimum score:

  | Group | ≥ 0.35 | ≥ 0.15 |
  |---|---|---|
  | Framing | 22 | 35 |
  | Pose | 29 | 47 |
  | Setting | 23 | 47 |
  | Medium | 62 | 72 |

  Whether those picks are *right* was not checked by eye. The preview is where the user judges that.
- Tags per image: about 25 at 0.35 and 47 at 0.15.

## Design — slice 1 (Sorter 3.11.0)

### Flow
New mode **Sort by Tag**, listed after Sort by Color. The form has a source folder, an output folder (blank =
`tag_sorted` inside the source), **Sort by**, and **Move files** (off by default). Then:

1. **Scan** the source and its subfolders with `ImageIndex.scan`. Anything inside the output folder or any
   `tag_sorted` folder is left out of the sort.
2. **Tag** pictures that have no cached WD tags. Skipped for Shape and Size. Stop keeps finished work.
3. **Preview** window: folders with counts, thumbnails, a Certainty slider.
4. **Copy or Move**, then a summary and, if there is one, **Open Unsure in Triage**.

### Sort by choices
Folder order below is also the tie-break order.

| Choice | Folder ← tags |
|---|---|
| Framing | Close-up ← close-up · Portrait ← portrait · Upper Body ← upper body · Cowboy Shot ← cowboy shot · Full Body ← full body · Wide Shot ← wide shot, very wide shot · Lower Body ← lower body |
| Pose | Standing · Sitting · Lying ← lying, on back, on stomach, on side · Kneeling · Squatting · All Fours |
| Setting | Indoors · Outdoors · Plain Background ← simple / white / grey / black background |
| Hair Color | Black · Brown · Blonde · Red ← red, orange · Pink · Purple · Blue ← blue, aqua · Green · Grey-White ← grey, white |
| Medium | Photo ← photorealistic, realistic · Painting ← traditional media, painting (medium), watercolor (medium) · Comic ← comic · Black and White ← monochrome, greyscale · Drawing ← sketch, lineart |
| Shape | Portrait · Landscape · Square (sides within 5%) |
| Size | Small (under 0.85 MP, the Dataset Builder's limit) · Medium (up to 2 MP) · Large |

### Picking the folder
A folder's score is its best tag score. The highest-scoring folder wins; ties go to the earlier one. Below
**Certainty** the image goes to **Unsure**. Untagged images (a failed read) go there too. Shape and Size are
exact and never use Unsure.

### Certainty *(my call)*
Slider from 15% to 60%, default 35% (the Dataset Builder's default). Tags are stored at 0.15 under their own
cache key (`wd_cache_name(0.15)`), so moving the slider re-files the preview at once with no re-tagging. The
Dataset Builder's 0.35 entries are untouched. PromptGen tags have no scores and are not used.

Storing more tags grows `image_index.db`: my estimate is several hundred MB if the whole of `G:` is tagged.

### Preview window
- Left: each folder with its count and a tick box. Unticked folders are skipped. Unsure starts ticked when
  copying and unticked when moving, so uncertain files stay put. *(my call)*
- Right: thumbnails of the selected folder in pages, each with its winning tag and score.
- Bottom: `Copy 1,204 images` or `Move 1,204 images`, progress and Stop.

### Writing
- `.txt` files travel with their image, as in the other sorts.
- A taken name gets `_2`, `_3`…, checked for the image and its `.txt` together.
- Copying again skips files already there with identical content, so a re-run doesn't pile up copies.
- Copy checks free disk space first and refuses if it won't fit.
- `tag_sort_log.csv` in the output folder records source, destination, folder, tag and score for every file, so
  a move can be traced back.
- One bad file is reported and skipped; it never stops the run.

### Tagger fix
`WDTagger` imports torch before creating its session and exposes `on_gpu`. When it is false, the tagging run
says so in the progress window and the main log.

## Later slices (each gets its own plan)
- **Slice 2:** your own rules (`red lips AND NOT hat` → "Red Lips") saved by name, and two-level sorts
  (Color → Framing). The rule engine also serves the Dataset Builder's planned "Add from library".
- **Slice 3:** light and tone (dark, bright, high contrast, soft) from pixels, no model.
- **Later:** look-alikes, mood, era, open space, text.

## Left to the builder
Page size, exact widget layout, wording of messages.
