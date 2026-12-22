# Sort by Tag (slice 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new Sorter mode that files a folder of images into subfolders by tag group, shape or size, after a preview.

**Architecture:** UI-free logic in `sorter/sorters/tag_sorter.py` (groups, choosing folders, tagging, writing), fed by the existing `ImageIndex`. A preview window in its own file re-files in memory as the Certainty slider moves. `gui.py` gets a form and the glue.

**Tech Stack:** Python 3.11.9 (`python`, never `py -3`), customtkinter, SQLite, onnxruntime-gpu 1.19.2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-22-sort-by-tag-design.md`

## Global Constraints

- Work only in this worktree (`.claude/worktrees/sort-by-tag`). The base checkout is what the user runs.
- `import gui` must not import torch or onnxruntime (`test_importing_gui_does_not_load_torch`).
- Tk objects are created on the main thread only; workers hand results over through queues or `after`.
- Nothing is copied or moved before the preview is confirmed. Nothing in the output is ever overwritten.
- Certainty: 0.15 to 0.60, default 0.35. Tags are stored under `wd_cache_name(0.15)`.
- Default output folder name: `tag_sorted`. Uncertain folder name: `Unsure`. Log name: `tag_sort_log.csv`.
- No new dependencies. No network access without the user's yes.
- Never test against the real `sorter/image_index.db`; use `tmp_path`.
- Commit messages end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`. Do not push.

**Test baseline (2026-12-22):** 482 passed, 2 skipped, when run as separate groups (GUI files apart from the
rest). In one single-process run, a test at about position 314, in the `test_gui_dataset.py` WD-download
group, failed once and then passed in its group. Treat it as timing-sensitive, and re-run that file alone
before blaming a change. `tests/test_extract_primary_checkpoint.py` can't be collected (old, unrelated).

## Review Focus

1. **A second run on the same source**, with `tag_sorted` from the first run inside it: earlier output is not sorted again, and copying adds nothing new. (Tasks 2, 4)
2. **Same file name in different subfolders**: both arrive, neither overwrites the other or the other's `.txt`. (Task 4)
3. **Source inside the output folder** (output = parent folder): the images are still sorted, not all filtered out as "already output". (Task 2)
4. **Stop during a long tagging run**: finished tags are kept, nothing is copied, and running again continues. (Tasks 3, 6)
5. **A file deleted or locked between preview and copy**: it is reported and the rest continue. (Task 4)

---

### Task 1: The tagger uses the GPU when it runs alone

**Files:**
- Modify: `sorter/core/captioner.py` (`WDTagger.__init__`)
- Test: `tests/test_captioner.py`

**Interfaces:**
- Produces: `WDTagger.on_gpu: bool`

- [ ] **Step 1: Write the failing tests.** Put a fake `onnxruntime` in `sys.modules` whose `InferenceSession` accepts `(path, providers=...)`, returns a configurable `get_providers()`, and has one input with shape `[None, 448, 448, 3]`. Write a one-row `selected_tags.csv` in `tmp_path`.

```python
def test_wd_tagger_loads_torch_before_onnxruntime(...):
    # builtins.__import__ is wrapped to record names
    WDTagger(tmp_path)
    assert order.index("torch") < order.index("onnxruntime")

def test_wd_tagger_reports_cpu_fallback(...):
    # get_providers() == ["CPUExecutionProvider"]
    assert WDTagger(tmp_path).on_gpu is False

def test_wd_tagger_reports_gpu(...):
    # get_providers() == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert WDTagger(tmp_path).on_gpu is True

def test_wd_tagger_still_loads_when_torch_is_broken(...):
    # the wrapped __import__ raises OSError for "torch"
    assert WDTagger(tmp_path).on_gpu is False      # fake session reports CPU only
```

- [ ] **Step 2: Run** `python -m pytest tests/test_captioner.py -q -k wd_tagger`. Expected: FAIL (`on_gpu` missing, torch not imported).
- [ ] **Step 3: Implement.** In `__init__`, import torch inside `try/except (ImportError, OSError)` before `import onnxruntime`. Comment why: torch's package brings the CUDA and cuDNN DLLs onnxruntime needs, and without them it silently uses the CPU. Set `on_gpu` from `session.get_providers()`.
- [ ] **Step 4: Run** `python -m pytest tests/test_captioner.py -q`. Expected: all pass.
- [ ] **Step 5: Check for real.** In a fresh process that imports nothing but `core.captioner`, load `WDTagger` from the base checkout's `sorter/models/wd-eva02-large-tagger-v3` and print `on_gpu`. Expected: `True`.
- [ ] **Step 6: Commit** `Captioner: WD tagger loads torch first so it runs on the GPU when used alone`

### Task 2: Groups and choosing a folder

**Files:**
- Create: `sorter/sorters/tag_sorter.py`
- Test: `tests/test_tag_sorter.py`

**Interfaces:**
- Consumes: `ImageRow` (`core.image_index`), `SMALL_MP` (`sorters.dataset_builder`)
- Produces:

```python
STORE_THRESHOLD = 0.15; CERTAINTY_MAX = 0.60; CERTAINTY_DEFAULT = 0.35
UNSURE = "Unsure"; DEFAULT_OUTPUT_NAME = "tag_sorted"
Tags = List[Tuple[str, Optional[float]]]

@dataclass(frozen=True)
class SortGroup:
    name: str
    folders: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()       # (folder, tags), in tie-break order
    measure: Optional[Callable[[ImageRow], str]] = None         # set for Shape and Size
    @property
    def needs_tags(self) -> bool: ...

GROUPS: Dict[str, SortGroup]      # Framing, Pose, Setting, Hair Color, Medium, Shape, Size

@dataclass(frozen=True)
class Assignment:
    row: ImageRow; folder: str; tag: str; score: Optional[float]

def eligible_rows(rows: List[ImageRow], source: str, output: str) -> List[ImageRow]
def assign(rows: List[ImageRow], tags: Dict[str, Tags], group: SortGroup, certainty: float) -> List[Assignment]
def folder_counts(assignments: List[Assignment], group: SortGroup) -> List[Tuple[str, int]]
```

Folders and tags are exactly the spec's "Sort by choices" table. `folder_counts` keeps group order, leaves out empty folders, and puts `Unsure` last.

- [ ] **Step 1: Write the failing tests.** Use a helper that builds an `ImageRow` from path, width, height and pixel hash.

```python
def test_strongest_folder_wins():
    # tags: ("upper body", .41), ("full body", .52)
    assert (a.folder, a.tag, a.score) == ("Full Body", "full body", .52)

def test_a_tie_goes_to_the_earlier_folder():            # close-up .5, portrait .5 -> "Close-up"
def test_below_certainty_is_unsure():                   # full body .34: "Unsure" at .35, "Full Body" at .34
def test_untagged_and_unrelated_tags_are_unsure():      # pixel missing; and only ("lips", .9)
def test_several_tags_can_mean_one_folder():            # "white background" .6 -> "Plain Background"
def test_shape():     # 100x105 Square, 100x106 Portrait, 106x100 Landscape
def test_size():      # 849_999 px Small, 850_000 Medium, 2_000_000 Medium, 2_000_001 Large
def test_shape_and_size_never_use_unsure():             # tags={}, certainty=.6
def test_counts_follow_group_order_with_unsure_last():

def test_earlier_output_is_not_sorted_again():
    # source C:\s, output C:\out: C:\s\tag_sorted\Full Body\x.png and C:\s\deep\tag_sorted\y.png dropped, C:\s\a.png kept
def test_custom_output_inside_source_is_left_out():     # output C:\s\picked
def test_source_inside_output_is_still_sorted():        # source C:\out\s, output C:\out -> C:\out\s\a.png kept
def test_source_that_is_itself_inside_a_tag_sorted_folder():   # source C:\x\tag_sorted\Unsure -> its images are kept

@pytest.mark.skipif(not wd_present(), reason="WD tagger not downloaded")
def test_every_tag_exists_in_the_wd_vocabulary():
```

- [ ] **Step 2: Run** `python -m pytest tests/test_tag_sorter.py -q`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** In `eligible_rows`, look for `tag_sorted` only in the part of the path *below* the source, and apply the output filter only when the output is strictly inside the source. Compare paths case-insensitively (`os.path.normcase`).
- [ ] **Step 4: Run again.** Expected: pass, with the vocabulary test skipped in this worktree. Run that check once against the base checkout's `selected_tags.csv` and note the result.
- [ ] **Step 5: Commit** `Sort by Tag: groups and folder choice`

### Task 3: Tag what's missing

**Files:**
- Modify: `sorter/sorters/tag_sorter.py`, `sorter/core/image_index.py`
- Test: `tests/test_tag_sorter.py`, `tests/test_image_index.py`

**Interfaces:**
- Consumes: `WDTagger.on_gpu`, `ImageIndex.put_tags`, `wd_cache_name`, `prepare_image(path)` (`sorters.dataset_builder`)
- Produces:

```python
# ImageIndex
def tags_for(self, pixels: Iterable[str], model: str) -> Dict[str, List[Tuple[str, Optional[float]]]]
    # tagged pixels only; tagged with nothing found -> []

# tag_sorter
@dataclass
class TagStats:
    cached: int = 0; tagged: int = 0; failed: List[Tuple[str, str]] = field(default_factory=list)
    cancelled: bool = False; on_gpu: Optional[bool] = None        # None = model never loaded

def default_tagger(): ...          # WDTagger(WD_DIR, STORE_THRESHOLD)
def tag_missing(index, rows, tagger_factory=default_tagger, progress=None, cancel=None, on_loaded=None) -> TagStats
    # progress(done, total, name); on_loaded(on_gpu: bool)
```

- [ ] **Step 1: Write the failing tests** with a fake tagger (`tags(img)`, `close()`, `on_gpu`, `name`).

```python
def test_tags_for_returns_only_tagged_pixels():         # missing -> absent key, tagged empty -> []
def test_tags_for_handles_more_than_sqlite_variable_limit():   # 40_000 pixels, 1 tagged
def test_identical_pictures_are_tagged_once():          # 2 rows, same pixel hash -> 1 call
def test_cached_pictures_do_not_load_the_model():       # the factory raises if called
def test_one_unreadable_file_does_not_stop_the_run():   # failed has it, the others are stored
def test_stop_keeps_finished_tags_and_a_rerun_continues():
    # cancel after 2 of 5 -> cancelled, 2 stored; rerun -> cached == 2, tagged == 3
def test_model_is_closed_after_success_stop_and_error():
def test_existing_dataset_builder_tags_are_untouched():  # the "...@0.35" entry is unchanged
```

- [ ] **Step 2: Run** `python -m pytest tests/test_tag_sorter.py tests/test_image_index.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Chunk `tags_for` at 500 hashes per query. Use the existing `task='tags'` marker row in `captions` to tell "tagged, nothing found" from "never tagged". Store each result as it finishes.
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit** `Sort by Tag: tag missing pictures, resumable`

### Task 4: Copy or move into folders

**Files:**
- Modify: `sorter/sorters/tag_sorter.py`
- Test: `tests/test_tag_sorter.py`

**Interfaces:**
- Consumes: `Assignment`; `FileOperationsHandler.move_image_with_metadata(src, dest, move_files) -> (bool, list)`; `_free_path(target, sidecar_exts=(".txt",))` (`sorters.duplicate_finder`)
- Produces:

```python
class NotEnoughSpace(Exception):   # .needed, .free (bytes)

@dataclass
class SortResult:
    done: Dict[str, int]; already_there: int; failed: List[Tuple[str, str]]
    moved_paths: List[str]; cancelled: bool

def write_sort(assignments, output: str, move: bool, progress=None, cancel=None, logger=None) -> SortResult
```

- [ ] **Step 1: Write the failing tests** with small real images in `tmp_path`.

```python
def test_copy_keeps_sources_and_brings_the_txt():
def test_move_removes_sources_and_lists_moved_paths():
def test_same_name_different_picture_keeps_both():      # a/x.png + x.txt, b/x.png + x.txt -> x, x_2, each with its own txt
def test_a_lone_txt_in_the_output_is_not_overwritten():
def test_copying_again_adds_nothing():
    # includes the x / x_2 pair: second run -> already_there == 2 and the file count is unchanged
def test_moving_an_identical_file_keeps_both():         # a move never drops a source because a twin exists
def test_a_vanished_file_is_reported_and_the_rest_continue():
def test_copy_refuses_when_it_will_not_fit():           # monkeypatched shutil.disk_usage -> NotEnoughSpace, no folders made
def test_stop_leaves_the_rest_in_place():
def test_log_lists_every_file():
    # header: time,action,source,destination,folder,tag,score ; a second run appends without a second header
```

- [ ] **Step 2: Run** `python -m pytest tests/test_tag_sorter.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** For copies, walk the names `x`, `x_2`, … that exist: if one has the same size and its SHA-256 equals `row.file_sha256`, count it as `already_there`; otherwise take the first free name. Write the log as UTF-8 with BOM so Excel opens it correctly, one line after each finished file.
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit** `Sort by Tag: copy or move with a log, never overwriting`

### Task 5: Preview window

**Files:**
- Create: `sorter/tag_preview_window.py`
- Test: `tests/test_tag_preview_window.py`

**Interfaces:**
- Consumes: everything from Tasks 2 and 4; `ImageIndex.thumbnail(path)`, `ImageIndex.drop(paths)`
- Produces:

```python
class TagPreviewWindow(ctk.CTkToplevel):
    PAGE_SIZE = 40
    def __init__(self, parent, index, rows, tags, group, output: str, move: bool,
                 log_fn, on_triage: Callable[[str, List[str]], None])
    # state used by tests: assignments, certainty, ticked: Dict[str, bool], selected, page, busy, result
    def set_certainty(self, value: float) -> None
    def toggle(self, folder: str) -> None
    def select(self, folder: str) -> None
    def chosen(self) -> List[Assignment]
    def start(self, confirm: bool = True) -> None
```

- [ ] **Step 1: Write the failing tests**, using the `root` and `pump` pattern of `tests/test_duplicates_window.py`.

```python
def test_lists_folders_with_counts():
def test_certainty_refiles_without_a_model():           # .35 -> .15 moves a .20 image out of Unsure
def test_ticks_survive_a_certainty_change():
def test_unsure_starts_ticked_for_copy_and_unticked_for_move():
def test_button_names_the_action_and_count():           # "Copy 3 images" / "Move 3 images"; disabled at 0
def test_shape_and_size_hide_the_certainty_slider():
def test_selected_folder_that_empties_falls_back_to_the_first():
def test_start_writes_only_ticked_folders():
def test_declining_the_confirmation_writes_nothing():
def test_moved_files_leave_the_index():                 # index.rows no longer lists them
def test_not_enough_space_shows_the_two_sizes_and_writes_nothing():
def test_triage_button_appears_only_when_unsure_was_written():
    # calls on_triage(<output>\Unsure, the four fullest folder names)
def test_closing_while_writing_stops_and_waits():
```

- [ ] **Step 2: Run** `python -m pytest tests/test_tag_preview_window.py -q`. Expected: FAIL (no module).
- [ ] **Step 3: Implement**, following `DuplicatesWindow`: one thumbnail worker, one poller, one write worker. While the slider is dragged, re-file at most every 150 ms.
- [ ] **Step 4: Run again.** Expected: pass.
- [ ] **Step 5: Commit** `Sort by Tag: preview window`

### Task 6: The Sort by Tag mode

**Files:**
- Modify: `sorter/gui.py`
- Test: `tests/test_gui_tag_sort.py`; `tests/test_gui_dataset.py` must pass unchanged

**Interfaces:**
- Consumes: Tasks 2, 3 and 5
- Produces: mode `"Sort by Tag"` after `"Sort by Color"`; `sort_by_tag()`; `self._tag_factory` (replaceable in tests); and a shared download prompt taken out of the Dataset Builder:

```python
def _ensure_wd(self, title: str, on_ready: Callable[[], None],
               on_unavailable: Callable[[Optional[Exception]], None]) -> None
    # already present -> on_ready() at once; user says no -> on_unavailable(None); download fails -> on_unavailable(error)
```

- [ ] **Step 1: Write the failing tests**, using the `run_app` subprocess pattern of `tests/test_gui_dataset.py`.

```python
def test_mode_is_listed_after_color_and_shows_its_form():
def test_needs_a_source_folder():
def test_output_equal_to_source_is_refused():
def test_framing_scans_tags_and_opens_the_preview():
def test_shape_never_asks_for_or_loads_the_model():
def test_declining_the_download_stops_without_a_preview():
def test_stop_during_tagging_opens_no_preview_and_says_how_many_are_kept():
def test_cpu_fallback_is_logged():                      # fake tagger with on_gpu False -> "running on the CPU" in the log
def test_low_graphics_memory_asks_first():
def test_model_load_failure_shows_the_error():
def test_no_images_left_after_filtering_says_so():
```

- [ ] **Step 2: Run** `python -m pytest tests/test_gui_tag_sort.py -q`. Expected: FAIL.
- [ ] **Step 3: Move the download prompt into `_ensure_wd`** and make the Dataset Builder use it. Its messages and its fall-back to PromptGen stay as they are. Run `python -m pytest tests/test_gui_dataset.py -q`. Expected: pass, unchanged.
- [ ] **Step 4: Add the form, `sort_by_tag()` and the wiring**: `_switch_mode` (including its hide list), `run_operation`, both branches of `_choose_directory`. Do the scan, tagging and `tags_for` on one worker thread with `ProgressWindow` and `eta_text`. Handle `IndexCorrupt` as `_dataset_start` does. The Triage callback opens `TriageWindow` on the Unsure folder with `dest_root` set to the output folder.
- [ ] **Step 5: Run** both GUI files. Expected: pass.
- [ ] **Step 6: Commit** `Sort by Tag: new mode in Sorter`

### Task 7: Real-image check, docs and version

**Files:**
- Modify: `sorter/version.py` (3.11.0), `sorter/CHANGELOG.md`, `sorter/README.md`, `README.md`, `VERSION.md` (repo 3.13.0), `ROADMAP.md`

- [ ] **Step 1: Real run.** Copy 200 random images from `G:\sdxl_collection\sdxl_reference_collection` into the scratchpad, use an index there, and run scan, tagging and `write_sort` (copy) for Framing, Setting and Medium. Record: `on_gpu`, seconds per image, counts per folder at 0.15, 0.35 and 0.60, and index growth per image. The sources must be unchanged.
- [ ] **Step 2: Window check.** Open the real preview on that set and take one screenshot to check the layout, without publishing it anywhere.
- [ ] **Step 3: Docs.** Changelog and README entries for the mode. ROADMAP: mark this slice done, add slices 2 and 3, add the unexplained 8.6 s per image in past Dataset Builder runs, and correct the "WD tagger is untested" notes in `ROADMAP.md`, `VERSION.md` and `sorter/README.md`: it has been used on 87 images.
- [ ] **Step 4: Full suite in parallel groups** (GUI files, window files, the rest). Expected: no failures, 2 or 3 skipped.
- [ ] **Step 5: Commit** `Sorter 3.11.0: Sort by Tag`, then report the Step 1 numbers to the user. Merging and pushing wait for their OK.
