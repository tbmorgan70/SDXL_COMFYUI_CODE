"""
Tag Sorter — file images into folders by what is in them, or by shape or size.

Works from the image index: WD tags are stored there per picture, so a picture
is tagged once and later sorts need no model. UI-free; the form lives in
gui.py and the preview in tag_preview_window.py.
"""

import csv
import hashlib
import os
import shutil
import stat
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.captioner import WD_DIR, WDTagger, wd_cache_name
from core.file_operations import FileOperationsHandler
from core.image_index import ImageIndex, ImageRow
from sorters.dataset_builder import SMALL_MP, prepare_image

# Tags are stored from this score up, so the preview's Certainty can go that
# low without running the model again
STORE_THRESHOLD = 0.15
CERTAINTY_MAX = 0.60
CERTAINTY_DEFAULT = 0.35
TAG_MODEL = wd_cache_name(STORE_THRESHOLD)      # the index's cache key for these tags

UNSURE = "Unsure"
DEFAULT_OUTPUT_NAME = "tag_sorted"
LOG_NAME = "tag_sort_log.csv"

LARGE_MP = 2.0
SQUARE_TOLERANCE = 1.05

Tags = List[Tuple[str, Optional[float]]]


def _shape(row: ImageRow) -> str:
    if max(row.width, row.height) <= min(row.width, row.height) * SQUARE_TOLERANCE:
        return "Square"
    return "Portrait" if row.height > row.width else "Landscape"


def _size(row: ImageRow) -> str:
    if row.pixels < SMALL_MP * 1_000_000:
        return "Small"
    return "Medium" if row.pixels <= LARGE_MP * 1_000_000 else "Large"


@dataclass(frozen=True)
class SortGroup:
    name: str
    folders: Tuple[Tuple[str, Tuple[str, ...]], ...]        # (folder, its tags), in tie-break order
    measure: Optional[Callable[[ImageRow], str]] = None     # Shape and Size: no tags involved

    @property
    def needs_tags(self) -> bool:
        return self.measure is None


GROUPS: Dict[str, SortGroup] = {g.name: g for g in (
    SortGroup("Framing", (
        ("Close-up", ("close-up",)),
        ("Portrait", ("portrait",)),
        ("Upper Body", ("upper body",)),
        ("Cowboy Shot", ("cowboy shot",)),
        ("Full Body", ("full body",)),
        ("Wide Shot", ("wide shot", "very wide shot")),
        ("Lower Body", ("lower body",)))),
    SortGroup("Pose", (
        ("Standing", ("standing",)),
        ("Sitting", ("sitting",)),
        ("Lying", ("lying", "on back", "on stomach", "on side")),
        ("Kneeling", ("kneeling",)),
        ("Squatting", ("squatting",)),
        ("All Fours", ("all fours",)))),
    SortGroup("Setting", (
        ("Indoors", ("indoors",)),
        ("Outdoors", ("outdoors",)),
        ("Plain Background", ("simple background", "white background", "grey background",
                              "black background")))),
    SortGroup("Hair Color", (
        ("Black", ("black hair",)),
        ("Brown", ("brown hair",)),
        ("Blonde", ("blonde hair",)),
        ("Red", ("red hair", "orange hair")),
        ("Pink", ("pink hair",)),
        ("Purple", ("purple hair",)),
        ("Blue", ("blue hair", "aqua hair")),
        ("Green", ("green hair",)),
        ("Grey-White", ("grey hair", "white hair")))),
    SortGroup("Medium", (
        ("Photo", ("photorealistic", "realistic")),
        ("Painting", ("traditional media", "painting (medium)", "watercolor (medium)")),
        ("Comic", ("comic",)),
        ("Black and White", ("monochrome", "greyscale")),
        ("Drawing", ("sketch", "lineart")))),
    SortGroup("Shape", (("Portrait", ()), ("Landscape", ()), ("Square", ())), _shape),
    SortGroup("Size", (("Small", ()), ("Medium", ()), ("Large", ())), _size),
)}


@dataclass(frozen=True)
class Assignment:
    row: ImageRow
    folder: str
    tag: str                    # the winning tag; for Unsure the best guess, "" when there is none
    score: Optional[float]


# ----------------------------------------------------------------------
# Choosing
# ----------------------------------------------------------------------

def _parts(path: str) -> Tuple[str, ...]:
    return Path(os.path.normcase(os.path.abspath(path))).parts


def eligible_rows(rows: List[ImageRow], source: str, output: str) -> List[ImageRow]:
    """Rows to sort: everything but what an earlier sort already put in the
    output folder (or in any tag_sorted folder) inside the source."""
    # The index stores real paths, so follow junctions and mapped drives here too
    src, out = _parts(os.path.realpath(source)), _parts(os.path.realpath(output))
    output_inside = len(out) > len(src) and out[:len(src)] == src

    def keep(row: ImageRow) -> bool:
        folders = _parts(row.path)[:-1]
        if DEFAULT_OUTPUT_NAME in folders[len(src):]:
            return False
        return not (output_inside and folders[:len(out)] == out)

    return [r for r in rows if keep(r)]


def _choose(row: ImageRow, tags: Tags, group: SortGroup, certainty: float) -> Assignment:
    scores = {tag: score for tag, score in tags if score is not None}
    folder, best_tag, best = UNSURE, "", None
    for name, names in group.folders:
        for tag in names:
            score = scores.get(tag)
            if score is not None and (best is None or score > best):
                folder, best_tag, best = name, tag, score
    if best is None or best < certainty:
        folder = UNSURE
    return Assignment(row, folder, best_tag, best)


def assign(rows: List[ImageRow], tags: Dict[str, Tags], group: SortGroup,
           certainty: float) -> List[Assignment]:
    """One folder per row. `tags` is keyed by pixel hash."""
    if group.measure is not None:
        return [Assignment(r, group.measure(r), "", None) for r in rows]
    return [_choose(r, tags.get(r.pixel_sha256, []), group, certainty) for r in rows]


def folder_counts(assignments: List[Assignment], group: SortGroup) -> List[Tuple[str, int]]:
    """(folder, images) for the folders that get any, Unsure last."""
    counts: Dict[str, int] = {}
    for a in assignments:
        counts[a.folder] = counts.get(a.folder, 0) + 1
    order = [name for name, _tags in group.folders] + [UNSURE]
    return [(name, counts[name]) for name in order if name in counts]


# ----------------------------------------------------------------------
# Tagging
# ----------------------------------------------------------------------

@dataclass
class TagStats:
    """Counts are pictures: identical copies share one set of tags."""
    cached: int = 0
    tagged: int = 0
    failed: List[Tuple[str, str]] = field(default_factory=list)     # (path, reason)
    cancelled: bool = False
    on_gpu: Optional[bool] = None                                   # None: the model wasn't needed


def default_tagger() -> WDTagger:
    """Loads weights: call on a worker thread."""
    return WDTagger(WD_DIR, STORE_THRESHOLD)


def tag_missing(index: ImageIndex, rows: List[ImageRow],
                tagger_factory: Callable[[], Any] = default_tagger,
                progress: Optional[Callable[[int, int, str], None]] = None,
                cancel: Optional[Callable[[], bool]] = None,
                on_loaded: Optional[Callable[[bool], None]] = None) -> TagStats:
    """Tag every picture that has no stored tags yet. Each result is stored as it
    finishes, so a stopped run carries on where it left off."""
    pictures = {r.pixel_sha256: r for r in reversed(rows)}      # first row of each picture
    known = index.tags_for(pictures, TAG_MODEL, only=())
    todo = [r for r in rows if r.pixel_sha256 not in known and pictures[r.pixel_sha256] is r]
    stats = TagStats(cached=len(known))
    if not todo:
        return stats
    tagger = tagger_factory()
    try:
        stats.on_gpu = tagger.on_gpu
        if on_loaded:
            on_loaded(tagger.on_gpu)
        for done, row in enumerate(todo, 1):
            if cancel and cancel():
                stats.cancelled = True
                break
            try:
                index.put_tags(row.pixel_sha256, TAG_MODEL,
                               tagger.tags(prepare_image(Path(row.path))))
                stats.tagged += 1
            except Exception as e:
                stats.failed.append((row.path, str(e) or type(e).__name__))
            if progress:
                progress(done, len(todo), os.path.basename(row.path))
    finally:
        tagger.close()
    return stats


# ----------------------------------------------------------------------
# Writing
# ----------------------------------------------------------------------

LOG_COLUMNS = ("time", "action", "source", "destination", "folder", "tag", "score")


class NotEnoughSpace(Exception):
    def __init__(self, needed: int, free: int):
        super().__init__(f"needs {needed / 1e9:.1f} GB, {free / 1e9:.1f} GB free")
        self.needed, self.free = needed, free


@dataclass
class SortResult:
    done: Dict[str, int] = field(default_factory=dict)              # folder -> files written
    already_there: int = 0
    failed: List[Tuple[str, str]] = field(default_factory=list)     # (path, reason)
    warnings: List[Tuple[str, str]] = field(default_factory=list)   # done, but its .txt wasn't
    moved_paths: List[str] = field(default_factory=list)
    cancelled: bool = False
    error: str = ""                                                 # what ended the run early


class _LastError:
    """FileOperationsHandler only logs why a file failed; this keeps the reason."""

    def __init__(self, logger):
        self.logger, self.reason = logger, ""

    def log_info(self, message, *a):
        if self.logger:
            self.logger.log_info(message, *a)

    def log_error(self, message, *a):
        self.reason = str(message)
        if self.logger:
            self.logger.log_error(message, *a)


def _sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _target(row: ImageRow, folder: Path, reuse: bool) -> Tuple[Path, bool]:
    """(where the file goes, whether this very file is already there). A name is only
    free when both the image's and its .txt's are. `reuse` False: an identical copy
    doesn't count, only the file itself."""
    source = Path(row.path)
    n = 1
    while True:
        target = folder / (source.name if n == 1 else f"{source.stem}_{n}{source.suffix}")
        if target.exists():
            if os.path.samefile(source, target):
                return target, True
            if reuse and target.stat().st_size == row.size and _sha256(target) == row.file_sha256:
                return target, True
        elif not target.with_suffix(".txt").exists():
            return target, False
        n += 1


def _check_space(assignments: List[Assignment], output: Path, move: bool) -> None:
    """Only files that need new room count: not a move within one drive, nor a copy
    that looks like it was made by an earlier run."""
    drive = os.path.splitdrive(output)[0].lower()
    needed = 0
    for a in assignments:
        if move and os.path.splitdrive(a.row.path)[0].lower() == drive:
            continue
        there = output / a.folder / os.path.basename(a.row.path)
        if not move and there.exists() and there.stat().st_size == a.row.size:
            continue
        needed += a.row.size
    if not needed:
        return
    existing = output
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    free = shutil.disk_usage(existing).free
    if needed > free:
        raise NotEnoughSpace(needed, free)


def write_sort(assignments: List[Assignment], output: str, move: bool,
               progress: Optional[Callable[[int, int, str], None]] = None,
               cancel: Optional[Callable[[], bool]] = None, logger=None) -> SortResult:
    """Copy or move each file into output/<folder>, never overwriting. Raises before
    touching anything when there isn't room or the log can't be opened; once files are
    being written it always returns, with `error` set if something ended the run."""
    out = Path(os.path.realpath(output))
    _check_space(assignments, out, move)
    out.mkdir(parents=True, exist_ok=True)
    log_path, result, errors = out / LOG_NAME, SortResult(), _LastError(logger)
    handler = FileOperationsHandler(errors)
    fresh = not log_path.exists()
    # The BOM (first write only) lets Excel read non-English names
    with open(log_path, "a", newline="", encoding="utf-8-sig" if fresh else "utf-8") as f:
        log = csv.writer(f)
        if fresh:
            log.writerow(LOG_COLUMNS)
            f.flush()
        try:
            for done, a in enumerate(assignments, 1):
                if cancel and cancel():
                    result.cancelled = True
                    break
                _write_one(a, out / a.folder, move, handler, errors, log, result)
                f.flush()
                if progress:
                    progress(done, len(assignments), os.path.basename(a.row.path))
        except Exception as e:          # e.g. the log can't grow on a full disk
            result.error = str(e) or type(e).__name__
            try:
                f.close()               # may fail again on what is still unwritten
            except OSError:
                pass
    return result


def _remove_partial(target: Path) -> str:
    """Delete an incomplete copy; "" or a note about the copy that had to stay."""
    try:
        os.chmod(target, stat.S_IWRITE)     # a copy of a read-only file is read-only too
        target.unlink()
        return ""
    except OSError:
        return f" (an incomplete copy was left at {target})"


def _add_missing_txt(source: str, target: Path) -> None:
    """An earlier copy may lack the .txt; an existing one is left alone."""
    txt, copied = Path(source).with_suffix(".txt"), target.with_suffix(".txt")
    if txt.exists() and not copied.exists():
        shutil.copy2(txt, copied)


def _write_one(a: Assignment, folder: Path, move: bool, handler, errors: _LastError, log,
               result: SortResult) -> None:
    source, target = a.row.path, None
    errors.reason = ""
    try:
        if not os.path.exists(source):
            raise OSError("the file is no longer there")
        target, already = _target(a.row, folder, reuse=not move)
        if already:
            result.already_there += 1
            try:
                _add_missing_txt(source, target)
            except OSError as e:
                result.warnings.append((source, f"its .txt couldn't be copied: {e}"))
            return
        ok, _files = handler.move_image_with_metadata(source, str(target), move)
        if not ok:
            raise OSError(errors.reason or "couldn't be written")
    except Exception as e:
        reason = str(e) or type(e).__name__
        # The name was free before, so whatever is there now is a partial copy
        if target is not None and target.exists() and os.path.exists(source):
            reason += _remove_partial(target)
        result.failed.append((source, reason))
        return
    if errors.reason:                       # the picture made it, its .txt didn't
        result.warnings.append((source, errors.reason))
    result.done[a.folder] = result.done.get(a.folder, 0) + 1
    if move:
        result.moved_paths.append(source)
    log.writerow((datetime.now().isoformat(timespec="seconds"), "moved" if move else "copied", source,
                  str(target), a.folder, a.tag, "" if a.score is None else round(a.score, 3)))
