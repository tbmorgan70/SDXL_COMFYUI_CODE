# Dataset Builder (slice 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Sorter mode that turns source folders into a style-LoRA training folder: review grid, local
captioning/tagging, style words stripped, trigger word added, `.txt` captions written beside copies.

**Architecture:** UI-free logic in `sorter/sorters/dataset_builder.py` (items, badges, caption
composition, manifest, writing) and `sorter/core/captioner.py` (models). Raw model output is cached in
two new tables of the existing `image_index.db`. A `DatasetWindow` (CTkToplevel, modelled on
`duplicates_window.py`) hosts the grid, side panel and an embedded `CropEditor`; a new "Dataset Builder"
mode in `gui.py` scans the folders and opens it.

**Tech Stack:** Python 3.11.9 (`python`, never `py -3`), CustomTkinter, Pillow, SQLite, torch 2.7 +
transformers 4.44.2 (Florence-2 PromptGen v2.0), onnxruntime-gpu 1.19.2 (WD tagger), huggingface_hub
0.29.3, pytest.

**Spec:** `docs/superpowers/specs/2026-12-06-dataset-builder-design.md`

## Global Constraints

- Never change, move or rename a source image; only read sources and write into the dataset folder.
- No model download without the user clicking through a dialog that shows the size. Tests never download.
- Models load on a worker thread and are unloaded at the end of every run (`del`, `gc.collect()`,
  `torch.cuda.empty_cache()`).
- Free-VRAM threshold before loading: **2.5 GB** (`torch.cuda.mem_get_info`); below it, ask
  Continue/Cancel.
- Tk/CTk image objects are created only on the main thread (decode PIL in workers, hand over via queue,
  `after()` poller) — see `TriageWindow` / `DuplicatesWindow`.
- PromptGen default folder: `D:\ComfyUI_windows_portable\ComfyUI\models\LLM\Florence-2-large-PromptGen-v2.0`.
  Load with `trust_remote_code=True`, `flash_attn` stripped from `get_imports`, `attn_implementation="sdpa"`,
  fp16 on CUDA (fp32 on CPU), processor with **`use_fast=False`**; `num_beams=3`, `max_new_tokens=512`,
  `do_sample=False`. Tasks `<GENERATE_TAGS>` and `<MORE_DETAILED_CAPTION>`.
- WD tagger: repo `SmilingWolf/wd-eva02-large-tagger-v3`, files `model.onnx` + `selected_tags.csv`, stored
  in `sorter/models/wd-eva02-large-tagger-v3/` (git-ignored). Default threshold **0.35**, general tags only.
- Near-duplicate rule: members within `PRETICK_DISTANCE` (2) of the keeper start unticked ("near-duplicate"),
  distance 3–6 stay ticked ("similar"); identical copies (certain sets) start unticked. Strictness "Normal".
- "Small" = under **0.85** megapixels (after crop).
- Crops: cut at source resolution in the preset's aspect ratio; never resized or AI-upscaled.
- Caption format values: `"tags+sentence"` (default), `"tags"`, `"sentence"`.
- Flagged words (`(flag)` rules of the global `scrub_rules.txt`) block writing until the caption is edited
  clean or the image is unticked.
- Release: Sorter **3.10.0**, repo **3.11.0**.
- Commands run from the worktree root; tests with `python -m pytest`.
- Checked-out files are CRLF: use the Edit tool for multi-line edits, not heredoc patches.

## Review Focus

1. **Odd source images** (CMYK JPEG, 16-bit PNG, EXIF-rotated phone photo, 100+ MP scan) — caption input
   and written copies come out upright RGB-compatible with no crash. → Task 2 `test_prepare_image_*`.
2. **The same picture in two source folders** — one copy ticked, the other unticked as near-duplicate,
   and the caption is computed once (shared pixel hash). → Task 3 `test_identical_copies_share_cache_and_one_is_ticked`.
3. **Captions edited in TagGUI, then the dataset re-opened in Sorter** — the on-disk `.txt` wins as an
   edit instead of being overwritten. → Task 4 `test_reopen_picks_up_external_txt_edits`.
4. **A source file deleted or its drive unplugged between review and Write** — that image is reported,
   the rest are written, manifest stays consistent. → Task 4 `test_write_skips_vanished_source`.
5. **Dataset names Windows can't use** (`a:b`, `name?`, trailing dot/space, `CON`) — rejected with a
   message before anything is created. → Task 2 `test_safe_dataset_name`.

---

### Task 1: Caption cache in the image index

**Files:**
- Modify: `sorter/core/image_index.py` (`_SCHEMA`, new methods on `ImageIndex`)
- Test: `tests/test_image_index.py` (append)

**Interfaces:**
- Produces:
  - `ImageIndex.get_caption(pixel: str, model: str, task: str) -> Optional[str]`
  - `ImageIndex.put_caption(pixel: str, model: str, task: str, text: str) -> None`
  - `ImageIndex.get_tags(pixel: str, model: str) -> Optional[List[Tuple[str, Optional[float]]]]`
    (None = never tagged; `[]` = tagged, nothing found)
  - `ImageIndex.put_tags(pixel: str, model: str, tags: List[Tuple[str, Optional[float]]]) -> None`

- [ ] **Step 1: Write the failing tests**

```python
def test_caption_roundtrip(tmp_path):
    idx = ImageIndex(tmp_path / "i.db")
    assert idx.get_caption("p1", "promptgen-v2", "<MORE_DETAILED_CAPTION>") is None
    idx.put_caption("p1", "promptgen-v2", "<MORE_DETAILED_CAPTION>", "a woman")
    idx.put_caption("p1", "promptgen-v2", "<MORE_DETAILED_CAPTION>", "a woman on a bed")  # replaces
    assert idx.get_caption("p1", "promptgen-v2", "<MORE_DETAILED_CAPTION>") == "a woman on a bed"

def test_tags_roundtrip_and_empty_is_not_none(tmp_path):
    idx = ImageIndex(tmp_path / "i.db")
    assert idx.get_tags("p1", "wd-eva02") is None
    idx.put_tags("p1", "wd-eva02", [("1girl", 0.98), ("hat", 0.41)])
    assert idx.get_tags("p1", "wd-eva02") == [("1girl", 0.98), ("hat", 0.41)]   # stored order kept
    idx.put_tags("p2", "wd-eva02", [])
    assert idx.get_tags("p2", "wd-eva02") == []
    idx.put_tags("p1", "wd-eva02", [("solo", None)])                            # replaces, not merges
    assert idx.get_tags("p1", "wd-eva02") == [("solo", None)]

def test_old_db_gains_caption_tables(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE images (path TEXT PRIMARY KEY, root TEXT, size INTEGER, mtime REAL,"
                      " width INTEGER, height INTEGER, file_sha256 TEXT, pixel_sha256 TEXT, dhash INTEGER,"
                      " has_meta INTEGER, parameters TEXT, thumb BLOB, error TEXT);")
    con.close()
    idx = ImageIndex(db)
    idx.put_caption("p", "m", "t", "x")
    assert idx.get_caption("p", "m", "t") == "x"
```

- [ ] **Step 2: Run** `python -m pytest tests/test_image_index.py -k "caption or tags" -v` — Expected: FAIL (`AttributeError: ... get_caption`).

- [ ] **Step 3: Implement.** Append to `_SCHEMA`:
  `captions(pixel_sha256, model, task, text, created REAL, PRIMARY KEY(pixel_sha256, model, task))` and
  `tags(pixel_sha256, model, tag, score REAL, pos INTEGER, PRIMARY KEY(pixel_sha256, model, tag))`.
  `put_tags` deletes the old rows and writes the new ones plus a marker row in `captions` with
  task `"tags"` and text `", ".join(tags)`, in one transaction under `self._lock`; `get_tags` returns None
  when the marker is missing, else rows ordered by `pos`.

- [ ] **Step 4: Run** the same command — Expected: PASS. Then `python -m pytest tests/test_image_index.py -v` — all pass.

- [ ] **Step 5: Commit** `git commit -am "Image index: caption and tag cache tables"` (add the test file).

---

### Task 2: Caption composition, style rules, image prep, names

**Files:**
- Create: `sorter/sorters/dataset_builder.py`
- Create: `sorter/style_rules.default.txt`
- Test: `tests/test_dataset_builder.py`

**Interfaces:**
- Consumes: `core.prompt_scrubber.PromptScrubber`, `parse_rules`, `_tidy`; `sorters.crop_tool.CropRect`,
  `open_oriented`, `workable`.
- Produces:
  - `CAPTION_FORMATS = ("tags+sentence", "tags", "sentence")`
  - `TEXT_MARKS = ("watermark", "signature", "text", "logo", "artist name", "web address")`
  - `@dataclass Composed: text: str; flags: List[str]` (flagged words found, lower-case, unique, in order)
  - `compose_caption(tags: List[str], sentence: str, fmt: str, trigger: str, style: PromptScrubber, scrub: PromptScrubber, edited: Optional[str] = None) -> Composed`
  - `mentions_text_marks(tags: List[str], sentence: str) -> bool`
  - `ensure_style_rules(dataset_dir: Path, sorter_dir: Path) -> Path`
  - `prepare_image(path: Path, rect: Optional[CropRect] = None) -> PIL.Image.Image` (upright, RGB, cropped)
  - `safe_dataset_name(name: str) -> Optional[str]` (None = unusable)

- [ ] **Step 1: Write the failing tests** (use `PromptScrubber(*parse_rules(...))` for rules)

```python
STYLE = "vintage => (remove)\nillustration => (remove)\nrealistic => (remove)\n" \
        "re:^an? (vintage )?(illustration|painting|drawing) (of|from) [^,]*?about => (remove)"
SCRUB = "teen girl => young woman\nteen => (flag)"

def test_compose_tags_plus_sentence_strips_style_and_adds_trigger():
    c = compose_caption(["1girl", "blonde hair", "realistic", "1girl"],
                        "A vintage illustration from a profile camera angle about a woman reclining on a bed.",
                        "tags+sentence", "dwpinup", style, scrub)
    assert c.text == "dwpinup, 1girl, blonde hair, a woman reclining on a bed."
    assert c.flags == []

def test_compose_formats():
    assert compose_caption(["hat"], "A woman.", "tags", "t", style, scrub).text == "t, hat"
    assert compose_caption(["hat"], "A woman.", "sentence", "t", style, scrub).text == "t, A woman."
    assert compose_caption(["hat"], "A woman.", "tags", "", style, scrub).text == "hat"

def test_compose_applies_global_rewrites_and_reports_flags():
    c = compose_caption(["teen"], "a teen girl at a motel", "tags+sentence", "t", style, scrub)
    assert "young woman" in c.text and c.flags == ["teen"]

def test_edited_caption_wins_but_is_still_flag_checked():
    c = compose_caption(["hat"], "x", "tags", "t", style, scrub, edited="my own words, teen")
    assert c.text == "my own words, teen" and c.flags == ["teen"]

def test_text_marks_whole_words_only():
    assert mentions_text_marks(["watermark"], "")
    assert mentions_text_marks([], "the image has a watermark in the bottom right corner")
    assert not mentions_text_marks(["textured background"], "fine texture")

def test_ensure_style_rules_copies_default_once(tmp_path):
    (tmp_path / "style_rules.default.txt").write_text("vintage => (remove)\n", encoding="utf-8")
    ds = tmp_path / "ds"; ds.mkdir()
    p = ensure_style_rules(ds, tmp_path)
    assert p == ds / "style_rules.txt" and "vintage" in p.read_text(encoding="utf-8")
    p.write_text("mine\n", encoding="utf-8")
    assert ensure_style_rules(ds, tmp_path).read_text(encoding="utf-8") == "mine\n"

def test_prepare_image_cmyk_16bit_and_exif(tmp_path):
    # CMYK JPEG, 16-bit PNG ("I;16"), JPEG with EXIF orientation 6 (stored 40x20 -> upright 20x40)
    ...  # build each with Pillow, then:
    assert prepare_image(cmyk).mode == "RGB"
    assert prepare_image(png16).mode == "RGB"
    assert prepare_image(rotated).size == (20, 40)
    assert prepare_image(rotated, CropRect(0, 0, 20, 20)).size == (20, 20)

@pytest.mark.parametrize("name,ok", [("David Wright pinups", "David Wright pinups"), ("a:b", None),
    ("name?", None), ("trail. ", None), ("CON", None), ("", None), ("  ok  ", "ok")])
def test_safe_dataset_name(name, ok):
    assert safe_dataset_name(name) == ok
```

- [ ] **Step 2: Run** `python -m pytest tests/test_dataset_builder.py -v` — Expected: FAIL (module missing).

- [ ] **Step 3: Implement** in `sorter/sorters/dataset_builder.py`.
  `compose_caption` order (when `edited` is None):
  1. Each tag through `style.scrub` then `scrub.scrub`; drop empty results; case-insensitive de-dup keeping
     first; collect flags.
  2. Sentence through `style.scrub` then `scrub.scrub`; strip leading `" ,.;:"`; collect flags.
  3. Body by format: tags → `", ".join(tags)`; sentence → sentence; tags+sentence → tags joined, `", "`,
     sentence (skip whichever is empty).
  4. `_tidy(body)`; prefix `f"{trigger}, "` when `trigger.strip()`.
  When `edited` is given: text = edited unchanged; flags = `scrub.scrub(edited).flags` words.
  Flags list = matched words lower-cased, unique, first-seen order.
  `prepare_image` = `workable(open_oriented(path)[1])` → `.convert("RGB")` → crop to the rounded rect.
  `safe_dataset_name`: strip whitespace; reject empty, any of `<>:"/\|?*`, control chars, trailing `.`
  or space (before strip of outer whitespace this means: reject if the stripped name ends in `.`), and
  reserved names `CON PRN AUX NUL COM1-9 LPT1-9` (case-insensitive, with or without extension).
  `sorter/style_rules.default.txt`: header comment in the scrubber's format explaining "words that
  describe the style, removed from captions", then the spec's default list (each `=> (remove)`), the
  `pin-up`/`pinup` pair, and the opening regex above.

- [ ] **Step 4: Run** the same command — Expected: PASS.

- [ ] **Step 5: Commit** `"Dataset builder: caption composition, style rules, image prep"`.

---

### Task 3: Dataset items, initial ticks, badges

**Files:**
- Modify: `sorter/sorters/dataset_builder.py`
- Test: `tests/test_dataset_builder.py` (append)

**Interfaces:**
- Consumes: `core.image_index.ImageRow`, `ImageIndex.scan/rows/not_duplicate_pairs`;
  `sorters.duplicate_finder.find_sets`, `DupSet`, `PRETICK_DISTANCE`, `keeper_key`.
- Produces:
  - `SMALL_MP = 0.85`
  - `@dataclass DatasetItem: source: str; pixel: str; width: int; height: int; has_meta: bool; ticked: bool = True; dup_of: Optional[str] = None; dup_kind: Optional[str] = None  # "near" | "similar"; crop: Optional[CropRect] = None; crop_preset: Optional[str] = None; crop_pixel: Optional[str] = None; tags: Optional[List[Tuple[str, Optional[float]]]] = None; sentence: Optional[str] = None; edited: Optional[str] = None; stale: bool = False; error: Optional[str] = None`
    with properties `cache_pixel -> str` (crop_pixel or pixel) and `megapixels -> float` (crop size if set).
  - `build_items(rows: List[ImageRow], certain: List[DupSet], probable: List[DupSet], errors: List[Tuple[str, str]] = ()) -> List[DatasetItem]`
    — ordered by folder then filename (natural sort); `dup_of` = keeper's source path; each
    `ImageIndex.error_rows(folders)` entry becomes an unticked item with `error` set (pixel `""`, size 0×0),
    so unreadable files show with a red badge instead of vanishing.
  - `badges(item: DatasetItem, composed: Optional[Composed]) -> List[str]` from
    `("error", "flagged", "near-duplicate", "similar", "small", "watermark", "stale", "generated")`, in that order.

- [ ] **Step 1: Write the failing tests** (build real images in `tmp_path`, scan with `ImageIndex`, run `find_sets(idx.rows([...]), "Normal", idx.not_duplicate_pairs())`)

```python
def test_identical_copies_share_cache_and_one_is_ticked(tmp_path):
    # same pixels saved in folders a/ and b/
    items = build_items(rows, certain, probable)
    a, b = items
    assert a.pixel == b.pixel
    assert [a.ticked, b.ticked].count(True) == 1
    loser = a if not a.ticked else b
    assert loser.dup_kind == "near" and loser.dup_of in (a.source, b.source)

def test_near_vs_similar_ticks():
    # DupSet probable with keeper K, extra E1 at distance 2, extra E2 at distance 5 — construct
    # ImageRow/DupSet directly; distance per extra comes from dhash: give rows dhashes 2 and 5 bits from K
    items = {i.source: i for i in build_items(rows, [], [probable_set])}
    assert items["K"].ticked and items["K"].dup_kind is None
    assert not items["E1"].ticked and items["E1"].dup_kind == "near"
    assert items["E2"].ticked and items["E2"].dup_kind == "similar"

def test_badges():
    it = DatasetItem(source="x.png", pixel="p", width=832, height=1216, has_meta=True)
    assert badges(it, None) == ["generated"]                      # 1.01 MP: not small
    it.width, it.height = 700, 1000                               # 0.70 MP
    assert "small" in badges(it, None)
    it.crop = CropRect(0, 0, 1000, 1000); it.width, it.height = 3000, 3000
    assert "small" not in badges(it, None)                        # crop is 1.0 MP
    it.tags = [("watermark", 0.9)]
    assert "watermark" in badges(it, None)
    assert badges(it, Composed("t, teen", ["teen"]))[0] == "flagged"

def test_unreadable_file_listed_unticked_with_error():
    items = build_items([], [], [], errors=[("bad.png", "cannot identify image file")])
    assert items[0].error and not items[0].ticked and badges(items[0], None)[0] == "error"
```

- [ ] **Step 2: Run** `python -m pytest tests/test_dataset_builder.py -k "items or ticks or badges or identical" -v` — Expected: FAIL.

- [ ] **Step 3: Implement** `build_items`. Distance of each probable extra = popcount(keeper.dhash ^ extra.dhash);
  `≤ PRETICK_DISTANCE` → unticked "near", else ticked "similar". Certain-set extras → unticked "near".
  Rows in no set → ticked, no dup fields. "watermark" badge uses `mentions_text_marks`.

- [ ] **Step 4: Run** `python -m pytest tests/test_dataset_builder.py -v` — Expected: PASS.

- [ ] **Step 5: Commit** `"Dataset builder: items, near-duplicate ticks, badges"`.

---

### Task 4: Manifest and writing the dataset

**Files:**
- Modify: `sorter/sorters/dataset_builder.py`
- Test: `tests/test_dataset_builder.py` (append)

**Interfaces:**
- Consumes: Tasks 2–3; `crop_tool.save_with_metadata`.
- Produces:
  - `MANIFEST_NAME = "dataset.json"`
  - `@dataclass DatasetSettings: name: str; output_root: str; trigger: str = ""; caption_format: str = "tags+sentence"; tagger: str = "promptgen"; wd_threshold: float = 0.35; promptgen_dir: str = <default>`
  - `class FlaggedCaptions(Exception): items: List[DatasetItem]`
  - `@dataclass WriteResult: written: int; skipped: List[Tuple[str, str]]  # (source, reason); out_dir: Path`
  - `write_dataset(items: List[DatasetItem], settings: DatasetSettings, captions: Dict[str, Composed], progress: Optional[Callable[[int, int, str], None]] = None) -> WriteResult`
    (`captions` keyed by item source)
  - `load_manifest(dataset_dir: Path) -> Optional[dict]` and `apply_manifest(items: List[DatasetItem], manifest: dict, dataset_dir: Path) -> None`

- [ ] **Step 1: Write the failing tests**

```python
def test_write_creates_pairs_and_manifest(tmp_path):
    res = write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    assert sorted(p.name for p in out.iterdir()) == ["0001.png", "0001.txt", "0002.jpg", "0002.txt", "dataset.json"]
    assert (out / "0001.txt").read_text(encoding="utf-8") == captions[items[0].source].text
    m = json.loads((out / "dataset.json").read_text(encoding="utf-8"))
    assert m["settings"]["trigger"] == settings.trigger
    assert m["items"][0]["source"] == items[0].source and m["items"][0]["output"] == "0001.png"
    for k in ("pixel", "crop", "crop_preset", "tags", "sentence", "final", "edited", "ticked"):
        assert k in m["items"][0]

def test_unticked_not_written_but_kept_in_manifest(tmp_path): ...
    # manifest has the unticked item with ticked False and output None; no file for it

def test_crop_written_at_source_resolution(tmp_path):
    # 2000x3000 source, crop CropRect(100, 100, 800, 1200) -> output is 800x1200, same format as source

def test_flagged_ticked_item_blocks_write(tmp_path):
    with pytest.raises(FlaggedCaptions) as e:
        write_dataset(items, settings, {**captions, items[0].source: Composed("t, teen", ["teen"])})
    assert e.value.items == [items[0]]
    assert not (Path(settings.output_root) / settings.name).exists()

def test_rewrite_replaces_only_manifest_files(tmp_path):
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    (out / "notes.txt").write_text("mine", encoding="utf-8")
    items[1].ticked = False
    write_dataset(items, settings, captions)
    assert (out / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert not (out / "0002.jpg").exists() and (out / "0001.png").exists()

def test_write_skips_vanished_source(tmp_path):
    Path(items[0].source).unlink()
    res = write_dataset(items, settings, captions)
    assert res.written == len([i for i in items if i.ticked]) - 1
    assert res.skipped[0][0] == items[0].source

def test_reopen_restores_state(tmp_path):
    # set crop / edited / ticked False on items, write, rebuild fresh items, apply_manifest -> same values

def test_reopen_picks_up_external_txt_edits(tmp_path):
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    (out / "0001.txt").write_text("edited in taggui", encoding="utf-8")
    fresh = build_items(...)      # same sources
    apply_manifest(fresh, load_manifest(out), out)
    assert fresh[0].edited == "edited in taggui"
```

- [ ] **Step 2: Run** `python -m pytest tests/test_dataset_builder.py -k "write or manifest or reopen or flagged" -v` — Expected: FAIL.

- [ ] **Step 3: Implement.** Check flags before creating anything. Number ticked items `0001…` in list
  order. Uncropped: `shutil.copy2` (keeps format and bytes). Cropped: `prepare_image(...)` then
  `save_with_metadata(img, src_img, out/"0001")`. Write `.txt` as UTF-8 without BOM. Before writing,
  delete only the files listed as outputs (image + `.txt`) in an existing manifest. Write the manifest
  last (`settings` as a dict, `items` in grid order, crop as `[x, y, w, h]` or null).
  `apply_manifest` matches by `source`; restores `ticked`, `crop`, `crop_preset`, `crop_pixel`, `edited`;
  if an item's `.txt` exists and differs from the manifest `final`, its content becomes `edited`.

- [ ] **Step 4: Run** `python -m pytest tests/test_dataset_builder.py -v` — Expected: PASS.

- [ ] **Step 5: Commit** `"Dataset builder: write training folder and manifest"`.

---

### Task 5: Captioners

**Files:**
- Create: `sorter/core/captioner.py`
- Modify: `.gitignore` (add `sorter/models/`)
- Test: `tests/test_captioner.py`

**Interfaces:**
- Produces:
  - `@dataclass CaptionResult: tags: List[Tuple[str, Optional[float]]]; sentence: str`
  - `PROMPTGEN_DEFAULT_DIR`, `WD_REPO = "SmilingWolf/wd-eva02-large-tagger-v3"`,
    `WD_DIR = <sorter>/models/wd-eva02-large-tagger-v3`, `MIN_FREE_VRAM_GB = 2.5`
  - `class PromptGen: name = "promptgen-v2"; __init__(model_dir: str, device: Optional[str] = None); tags(img) -> List[Tuple[str, None]]; sentence(img) -> str; close() -> None`
  - `class WDTagger: name = "wd-eva02-large-v3"; __init__(model_dir: Path, threshold: float = 0.35); tags(img) -> List[Tuple[str, float]]; close() -> None`
  - `free_vram_gb() -> Optional[float]` (None when CUDA is unavailable)
  - `wd_present(model_dir: Path = WD_DIR) -> bool`; `wd_download_size() -> int` (bytes, via
    `HfApi().model_info(WD_REPO, files_metadata=True)`); `download_wd(model_dir: Path = WD_DIR, progress=None) -> None`
    (`hf_hub_download` of both files into `model_dir`)
  - `parse_wd_tags(probs: np.ndarray, tag_rows: List[Tuple[str, int]], threshold: float) -> List[Tuple[str, float]]`

- [ ] **Step 1: Write the failing tests**

```python
def test_parse_wd_tags_keeps_general_above_threshold_sorted():
    rows = [("general", 9), ("1girl", 0), ("blonde_hair", 0), ("hatsune_miku", 4), (">_<", 0), ("hat", 0)]
    probs = np.array([0.9, 0.99, 0.6, 0.95, 0.5, 0.2], dtype=np.float32)
    assert parse_wd_tags(probs, rows, 0.35) == [("1girl", pytest.approx(0.99)),
        ("blonde hair", pytest.approx(0.6)), (">_<", pytest.approx(0.5))]   # rating(9)/character(4) dropped,
                                                                           # underscores -> spaces except kaomoji

def test_wd_present(tmp_path):
    assert not wd_present(tmp_path)
    (tmp_path / "model.onnx").write_bytes(b"x"); (tmp_path / "selected_tags.csv").write_text("x")
    assert wd_present(tmp_path)

@pytest.mark.skipif(os.environ.get("SORTER_SLOW") != "1" or not Path(PROMPTGEN_DEFAULT_DIR).is_dir(),
                    reason="set SORTER_SLOW=1 with the PromptGen model on disk")
def test_promptgen_real_smoke():
    # 3 images from C:\Users\tbmor\Desktop\sdxl_collection\sdxl_reference_collection\sdxl_reference_images2\Sirens_pinups_david_wright
    before = torch.cuda.memory_allocated()
    pg = PromptGen(PROMPTGEN_DEFAULT_DIR)
    for img in imgs:
        assert pg.tags(img) and len(pg.sentence(img)) > 20
    pg.close()
    assert torch.cuda.memory_allocated() - before < 200 * 2**20
```

- [ ] **Step 2: Run** `python -m pytest tests/test_captioner.py -v` — Expected: FAIL (module missing); the slow test is skipped.

- [ ] **Step 3: Implement.** Import torch/transformers/onnxruntime inside the constructors (keeps GUI
  start fast). PromptGen loading exactly as in Global Constraints; `tags()` splits the `<GENERATE_TAGS>`
  output on commas, strips, drops empties. WD preprocessing (standard for v3 taggers): pad to square on
  white, resize to the model input size (read from the ONNX input shape, 448) with BICUBIC, RGB→BGR,
  float32 0–255, NHWC batch of 1; `selected_tags.csv` columns `tag_id,name,category,count`. Providers
  `["CUDAExecutionProvider", "CPUExecutionProvider"]`. Kaomoji kept with underscores: `{"0_0", "(o)_(o)",
  "+_+", "+_-", "._.", "<o>_<o>", "<|>_<|>", "=_=", ">_<", "3_3", "6_9", ">_o", "@_@", "^_^", "o_o",
  "u_u", "x_x", "|_|", "||_||"}`. `close()` deletes the model/session, `gc.collect()`,
  `torch.cuda.empty_cache()` when torch is loaded.

- [ ] **Step 4: Run** `python -m pytest tests/test_captioner.py -v` — Expected: PASS (slow skipped). Then
  `$env:SORTER_SLOW="1"; python -m pytest tests/test_captioner.py -v` — Expected: PASS including the smoke
  test (~10 s).

- [ ] **Step 5: Commit** `"Captioner: PromptGen and WD tagger backends"`.

---

### Task 6: CropEditor "confirm" mode

**Files:**
- Modify: `sorter/crop_editor.py` (`__init__`, `save`)
- Test: `tests/test_crop_editor.py` (append)

**Interfaces:**
- Produces: `CropEditor(..., on_confirm: Optional[Callable[[Path, CropRect, str], None]] = None)`. When set,
  `save(advance)` calls `on_confirm(self.path, self.rect, self.preset_label)` on the main thread instead of
  queueing a file write, and returns True; no file is created; `on_advance` behaves as today.

- [ ] **Step 1: Write the failing test** (follow the existing editor fixtures in `tests/test_crop_editor.py`)

```python
def test_confirm_mode_returns_rect_and_writes_nothing(root, tmp_path):
    got = []
    ed = CropEditor(root, preset_label="832×1216 — SDXL portrait 2:3", ai_enabled=False, model_path=None,
                    face_detector_factory=lambda: None, on_confirm=lambda p, r, l: got.append((p, r, l)))
    ed.load(img_path); pump_until_loaded(ed)
    assert ed.save(advance=False)
    assert got[0][0] == img_path and got[0][2].startswith("832×1216")
    assert abs(got[0][1].w / got[0][1].h - 832 / 1216) < 1e-6
    assert sorted(p.name for p in tmp_path.iterdir()) == [img_path.name]
```

- [ ] **Step 2: Run** `python -m pytest tests/test_crop_editor.py -k confirm -v` — Expected: FAIL (unexpected keyword).
- [ ] **Step 3: Implement** the branch at the top of `save()` after the load/rect checks.
- [ ] **Step 4: Run** `python -m pytest tests/test_crop_editor.py tests/test_triage_crop.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `"CropEditor: confirm mode that hands back the rect"`.

---

### Task 7: Dataset window

**Files:**
- Create: `sorter/dataset_window.py`
- Test: `tests/test_dataset_window.py`

**Interfaces:**
- Consumes: Tasks 1–6.
- Produces: `DatasetWindow(parent, index: ImageIndex, items: List[DatasetItem], settings: DatasetSettings, log_fn: Callable[[str], None], captioner_factory: Callable[[DatasetSettings], Tuple[object, Optional[object]]] = default_factory, sorter_dir: Path = <sorter>)`
  where the factory returns `(sentence_model, tag_model_or_None)`; with None, tags come from the
  sentence model's `tags()`. Public for tests: `caption_all() -> None`, `stop() -> None`,
  `busy: bool`, `composed(item) -> Composed`, `toggle(i: int)`, `set_edit(i: int, text: Optional[str])`,
  `apply_crop(i: int, rect: CropRect, preset: str)`, `write() -> Optional[WriteResult]`.

Layout (Find Duplicates look): top bar (dataset name, counts "N kept / M images", **Caption kept images**,
**Stop**, **Edit style rules**, **Write dataset**, **Open folder**); page bar (◀ ▶, `PAGE_SIZE = 40`);
left: thumbnail grid (`THUMB_SIZE = 150`, tick box, coloured badge strip — red for error/flagged, orange
for near-duplicate/small/watermark/stale, grey for similar/generated, MP under the thumb); right: side
panel with larger preview, badges in words, raw tags/sentence (read-only), final caption textbox
(editable; edits call `set_edit`), "reset to generated" link, **Crop…** (swaps the preview for an embedded
`CropEditor` in confirm mode; Enter confirms, Esc cancels), **Reject**. Keys: ←/→ move, Space toggles,
C crop. Style rules are re-read from `<dataset>/style_rules.txt` when the window regains focus.

Captioning worker (one thread per run): skip unticked items; for each item check the cache
(`get_tags(cache_pixel, tag_model.name)`, `get_caption(cache_pixel, sentence_model.name, "<MORE_DETAILED_CAPTION>")`);
if both cached, use them without loading models; otherwise load models lazily once (after the VRAM check
on the main thread before the run starts), run `prepare_image(source, crop)`, store results, post
`(index, tags, sentence)` to the queue; a failure posts `(index, error)`. Stop flag checked between
images. If a model fails to load, the run ends with a message giving the exception and the model
folder, and nothing is cached. Always `close()` the models in `finally`. `apply_crop` sets `crop`, `crop_preset`,
`crop_pixel = pixel_sha256(prepare_image(...))`, clears tags/sentence, sets `stale = edited is not None`,
and starts a one-item caption run. `write()` builds `{source: composed(item)}`, catches
`FlaggedCaptions` and shows a message listing the files (returns None), runs `write_dataset` on a worker
thread with a progress label, logs the result via `log_fn`, and reports skipped sources.

- [ ] **Step 1: Write the failing tests** (module-scoped `ctk.CTk()` root like `tests/test_duplicates_window.py`; a fake captioner with `name`, `tags()`, `sentence()`, `close()` that counts calls; helper `pump(win, until)` that calls `root.update()` until a condition or 10 s)

```python
def test_caption_all_fills_items_uses_cache_and_closes(root, setup):
    win = DatasetWindow(root, idx, items, settings, logs.append, captioner_factory=lambda s: (fake, None))
    win.caption_all(); pump(win, lambda: not win.busy)
    assert all(i.sentence for i in items if i.ticked)
    assert all(i.sentence is None for i in items if not i.ticked)
    assert fake.closed == 1
    calls = fake.calls
    win.caption_all(); pump(win, lambda: not win.busy)
    assert fake.calls == calls                       # second run is served from the index cache

def test_stop_mid_run_keeps_finished_results_and_closes(root, setup): ...
    # fake.sentence sleeps 0.2 s; stop() after the first result -> some captioned, fake.closed == 1, not busy

def test_failed_image_marks_error_and_run_continues(root, setup): ...

def test_flagged_blocks_write_until_edited(root, setup, monkeypatch):
    # fake returns sentence "a teen at the pool"; global scrub_rules has "teen => (flag)"
    monkeypatch.setattr(dataset_window.messagebox, "showwarning", lambda *a, **k: None)
    assert win.write() is None
    win.set_edit(0, "a young woman at the pool")
    res = win.write(); pump(win, lambda: not win.busy)
    assert (out / "0001.txt").read_text(encoding="utf-8").endswith("a young woman at the pool")

def test_apply_crop_recaptions_and_marks_stale_edit(root, setup): ...
    # after set_edit + apply_crop: item.crop set, crop_pixel != pixel, stale True, one new caption call
```

- [ ] **Step 2: Run** `python -m pytest tests/test_dataset_window.py -v` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `sorter/dataset_window.py` as described.
- [ ] **Step 4: Run** `python -m pytest tests/test_dataset_window.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `"Dataset window: review grid, captioning, crop, write"`.

---

### Task 8: "Dataset Builder" mode in the main window

**Files:**
- Modify: `sorter/gui.py` (mode list at line ~898, frames ~915, builders ~935, new `_build_dataset_form`,
  `_dataset_*` methods next to the Find Duplicates ones)
- Test: `tests/test_gui_dataset.py`

**Interfaces:**
- Consumes: Tasks 1–7; `ProgressWindow`, `DUP_INDEX_PATH`, `IndexCorrupt`/`rebuild_index` handling as in
  `_dup_start`.
- Produces: settings file `sorter/dataset_builder_settings.json` (git-ignored) with keys
  `folders, output_root, name, trigger, caption_format, tagger, wd_threshold, promptgen_dir`;
  `SorterGUI._dataset_settings() -> DatasetSettings`.

Form: folders list with ➕/➖ (same widgets as Find Duplicates), output root (Browse…), dataset name,
trigger word, caption format (segmented: "Tags + sentence" / "Tags" / "Sentence"), tagger (option menu:
"PromptGen (no download)" / "WD tagger (better tags)"), WD threshold entry (shown only for WD), PromptGen
folder (Browse…), **📚 Build…** button, one-line help text. Build: validate name with
`safe_dataset_name` (message on None), output root exists, ≥1 folder, PromptGen folder exists; if WD is
chosen and `not wd_present()`, ask "Download the WD tagger (X.X GB) from Hugging Face?" with the size from
`wd_download_size()` — No keeps PromptGen tags for this run; then free-VRAM check (`free_vram_gb() <
MIN_FREE_VRAM_GB` → "Only X.X GB of graphics memory is free (ComfyUI may be running). Continue anyway?";
`None` → "No NVIDIA GPU found — captioning will run on the CPU and be slow. Continue?").
Pass `index.error_rows(folders)` to `build_items`.
Then, like `_dup_start`: `ProgressWindow`, `index.scan(folders)`, `find_sets(index.rows(folders), "Normal",
index.not_duplicate_pairs())`, `build_items`, `apply_manifest` if `<root>/<name>/dataset.json` exists,
`ensure_style_rules`, open `DatasetWindow`.

- [ ] **Step 1: Write the failing tests** (pattern of `tests/test_gui_duplicates.py`)

```python
def test_dataset_mode_listed_and_form_built(gui):
    assert "Dataset Builder" in gui.mode_menu.cget("values")
    gui.mode_var.set("Dataset Builder"); gui._switch_mode("Dataset Builder")
    assert gui.dataset_frame.winfo_manager()

def test_settings_roundtrip(gui, tmp_path, monkeypatch): ...
    # set widgets, save, rebuild form -> same values; bad JSON file -> defaults, no crash

def test_build_rejects_bad_name(gui, monkeypatch):
    shown = []; monkeypatch.setattr(gui_mod.messagebox, "showerror", lambda *a: shown.append(a))
    gui.dataset_name_entry.insert(0, "a:b"); gui._dataset_build()
    assert shown and "name" in shown[0][1].lower()

def test_build_opens_window_with_items(gui, tmp_path, monkeypatch): ...
    # two images in a folder, fake factory patched in, index at tmp_path -> DatasetWindow opened with 2 items
```

- [ ] **Step 2: Run** `python -m pytest tests/test_gui_dataset.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** the form, settings, validation and build flow.
- [ ] **Step 4: Run** `python -m pytest tests/test_gui_dataset.py tests/test_gui_duplicates.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `"Dataset Builder mode in the main window"`.

---

### Task 9: Real-set check, docs and release

**Files:**
- Modify: `sorter/version.py`, `sorter/CHANGELOG.md`, `VERSION.md`, `sorter/README.md`, `README.md`
  (if it lists modes), `ROADMAP.md`

- [ ] **Step 1: Full suite** `python -m pytest -q` — Expected: all pass except failures already on main
  before this branch (record them; `tests/test_extract_primary_checkpoint.py` is a known old one if it fails).
- [ ] **Step 2: Real run** with `$env:SORTER_SLOW="1"; python -m pytest tests/test_captioner.py -v`, then a
  scripted build (no GUI clicks needed: `build_items` + PromptGen + `compose_caption` + `write_dataset`) over
  `C:\Users\tbmor\Desktop\sdxl_collection\sdxl_reference_collection\sdxl_reference_images2\Sirens_pinups_david_wright`
  into the session scratchpad. Save a proof sheet (thumbnails + final captions) and read it: style words
  gone, trigger first, watermark badges where captions mention one, no source file changed (compare
  mtimes before/after). Briefly open the real GUI window on the same folder to check layout.
- [ ] **Step 3: Release notes.** `version.py` → `VERSION = "3.10.0"`, `BUILD_DATE = "<today>"`,
  description "Dataset Builder (3.10.0)". CHANGELOG 3.10.0 entry (what it does, the reviewer calls, PromptGen
  `use_fast=False` note). VERSION.md → repo **3.11.0** "What's New in 3.11" with Sorter 3.10 + links to the
  spec and this plan. Sorter README: Dataset Builder section (steps, caption formats, style rules, flagged
  words block, output folder layout, TagGUI hand-off). ROADMAP: status line, ✅ "Dataset Builder slice 1
  (3.10)", Next Up "Try the Dataset Builder on a real style set", slice 2 items from the spec, idea #9 marked
  partly done.
- [ ] **Step 4: Commit** `"Sorter 3.10.0: Dataset Builder"`.
