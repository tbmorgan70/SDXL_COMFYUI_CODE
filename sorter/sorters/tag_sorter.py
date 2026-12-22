"""
Tag Sorter — file images into folders by what is in them, or by shape or size.

Works from the image index: WD tags are stored there per picture, so a picture
is tagged once and later sorts need no model. UI-free; the form lives in
gui.py and the preview in tag_preview_window.py.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.captioner import WD_DIR, WDTagger, wd_cache_name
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
    src, out = _parts(source), _parts(output)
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
