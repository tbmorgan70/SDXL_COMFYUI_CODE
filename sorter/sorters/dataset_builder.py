"""Dataset Builder: caption composition, style rules, image prep, dataset names.

UI-free. Later steps add items, badges, manifest and writing to this module.
"""
import json
import os
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PIL import Image

from core.image_index import ImageRow
from core.prompt_scrubber import PromptScrubber, _tidy
from sorters.duplicate_finder import PRETICK_DISTANCE, DupSet
from sorters.crop_tool import CropRect, open_oriented, save_with_metadata, workable

CAPTION_FORMATS = ("tags+sentence", "tags", "sentence")
TEXT_MARKS = ("watermark", "signature", "text", "logo", "artist name", "web address")

SMALL_MP = 0.85

STYLE_RULES_NAME = "style_rules.txt"
DEFAULT_STYLE_RULES_NAME = "style_rules.default.txt"

_TEXT_MARKS_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(m) for m in TEXT_MARKS) + r")(?!\w)", re.IGNORECASE)
_BAD_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL",
                   *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


@dataclass
class Composed:
    text: str
    flags: List[str]


def _add_flags(flags: List[str], result) -> None:
    for matched, _context in result.flags:
        word = matched.lower()
        if word not in flags:
            flags.append(word)


def compose_caption(tags: List[str], sentence: str, fmt: str, trigger: str,
                    style: PromptScrubber, scrub: PromptScrubber,
                    edited: Optional[str] = None) -> Composed:
    """Final caption text. A hand-edited caption is kept as typed (flags still checked)."""
    flags: List[str] = []
    if edited is not None:
        _add_flags(flags, scrub.scrub(edited))
        return Composed(edited, flags)

    clean_tags: List[str] = []
    seen = set()
    for tag in tags:
        styled = style.scrub(tag)
        if styled.changes:          # a style tag ("retro artstyle", "illustration"): leave it out
            continue
        result = scrub.scrub(styled.text)
        _add_flags(flags, result)
        text = result.text.strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            clean_tags.append(text)

    result = scrub.scrub(style.scrub(sentence).text)
    _add_flags(flags, result)
    clean_sentence = result.text.lstrip(" ,.;:")

    if fmt == "tags":
        parts = [", ".join(clean_tags)]
    elif fmt == "sentence":
        parts = [clean_sentence]
    else:
        parts = [", ".join(clean_tags), clean_sentence]
    body = _tidy(", ".join(p for p in parts if p))
    if trigger.strip():
        body = f"{trigger.strip()}, {body}" if body else trigger.strip()
    return Composed(body, flags)


def mentions_text_marks(tags: List[str], sentence: str) -> bool:
    """True if a tag or the sentence mentions a watermark, signature, etc. (whole words)."""
    return any(_TEXT_MARKS_RE.search(t) for t in [*tags, sentence])


def ensure_style_rules(dataset_dir: Path, sorter_dir: Path) -> Path:
    """The dataset's style rules file, copied from the shipped default the first time."""
    user = Path(dataset_dir) / STYLE_RULES_NAME
    if not user.is_file():
        shutil.copyfile(Path(sorter_dir) / DEFAULT_STYLE_RULES_NAME, user)
    return user


def prepare_image(path: Path, rect: Optional[CropRect] = None) -> Image.Image:
    """Upright RGB image, cropped to `rect` (rounded to whole pixels) when given."""
    img = workable(open_oriented(path)[1])
    if img.mode in ("RGBA", "LA", "PA", "La", "RGBa"):
        rgba = img.convert("RGBA")
        base = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(base, rgba)
    img = img.convert("RGB")
    if rect is not None:
        width, height = img.size
        left = min(max(round(rect.x), 0), width - 1)
        top = min(max(round(rect.y), 0), height - 1)
        right = min(max(round(rect.x + rect.w), left + 1), width)
        bottom = min(max(round(rect.y + rect.h), top + 1), height)
        img = img.crop((left, top, right, bottom))
    return img


def safe_dataset_name(name: str) -> Optional[str]:
    """The name trimmed, or None if it can't be a Windows folder name."""
    name = name.strip()
    if not name or name.endswith(".") or _BAD_NAME_CHARS.search(name):
        return None
    if name.split(".")[0].strip().upper() in _RESERVED_NAMES:
        return None
    return name


@dataclass
class DatasetItem:
    source: str
    pixel: str
    width: int
    height: int
    has_meta: bool
    ticked: bool = True
    dup_of: Optional[str] = None
    dup_kind: Optional[str] = None          # "near" | "similar"
    crop: Optional[CropRect] = None
    crop_preset: Optional[str] = None
    crop_pixel: Optional[str] = None
    tags: Optional[List[Tuple[str, Optional[float]]]] = None
    sentence: Optional[str] = None
    edited: Optional[str] = None
    stale: bool = False
    error: Optional[str] = None

    @property
    def cache_pixel(self) -> str:
        return self.crop_pixel or self.pixel

    @property
    def megapixels(self) -> float:
        if self.crop is not None:
            return self.crop.w * self.crop.h / 1_000_000
        return self.width * self.height / 1_000_000


def is_inside(path: str, folder: Path) -> bool:
    """True if `path` is `folder` or anywhere below it (Windows case rules)."""
    base = os.path.normcase(os.path.abspath(folder))
    target = os.path.normcase(os.path.abspath(path))
    return target == base or target.startswith(base.rstrip("\\/") + os.sep)


def _natural(text: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


def _sort_key(path: str):
    p = Path(path)
    return (_natural(str(p.parent)), _natural(p.name))


def build_items(rows: List[ImageRow], certain: List[DupSet], probable: List[DupSet],
                errors: List[Tuple[str, str]] = ()) -> List[DatasetItem]:
    """One item per image, folder then filename order. Duplicate extras get dup_of/dup_kind;
    near ones start unticked, merely similar ones stay ticked. Unreadable files are unticked."""
    items = {r.path: DatasetItem(r.path, r.pixel_sha256, r.width, r.height, r.has_meta)
             for r in rows}
    for dset in certain:
        for extra in dset.extras:
            it = items.get(extra.path)
            if it is not None:
                it.ticked, it.dup_of, it.dup_kind = False, dset.keeper.path, "near"
    for dset in probable:
        for extra in dset.extras:
            it = items.get(extra.path)
            if it is None:
                continue
            near = bin(dset.keeper.dhash ^ extra.dhash).count("1") <= PRETICK_DISTANCE
            it.ticked = not near
            it.dup_of = dset.keeper.path
            it.dup_kind = "near" if near else "similar"
    out = list(items.values())
    for path, message in errors:
        out.append(DatasetItem(path, "", 0, 0, False, ticked=False, error=message or "unreadable"))
    out.sort(key=lambda i: _sort_key(i.source))
    return out


def badges(item: DatasetItem, composed: Optional[Composed]) -> List[str]:
    found = []
    if item.error:
        found.append("error")
    if composed is not None and composed.flags:
        found.append("flagged")
    if item.dup_kind == "near":
        found.append("near-duplicate")
    elif item.dup_kind == "similar":
        found.append("similar")
    if not item.error and item.megapixels < SMALL_MP:
        found.append("small")
    if mentions_text_marks([t for t, _ in item.tags or []], item.sentence or ""):
        found.append("watermark")
    if item.stale:
        found.append("stale")
    if item.has_meta:
        found.append("generated")
    return found


MANIFEST_NAME = "dataset.json"
PROMPTGEN_DEFAULT_DIR = r"D:\ComfyUI_windows_portable\ComfyUI\models\LLM\Florence-2-large-PromptGen-v2.0"


@dataclass
class DatasetSettings:
    name: str
    output_root: str
    trigger: str = ""
    caption_format: str = "tags+sentence"
    tagger: str = "promptgen"
    wd_threshold: float = 0.35
    promptgen_dir: str = PROMPTGEN_DEFAULT_DIR


class FlaggedCaptions(Exception):
    def __init__(self, items: List[DatasetItem]):
        super().__init__(f"{len(items)} ticked caption(s) still flagged")
        self.items = items


class OutputConflict(Exception):
    """Numbered files in the dataset folder that this dataset didn't write (the user's own)."""

    def __init__(self, paths: List[Path]):
        names = ", ".join(p.name for p in paths[:10]) + (" …" if len(paths) > 10 else "")
        super().__init__(f"{len(paths)} file(s) in the dataset folder would be overwritten: {names}")
        self.paths = paths


@dataclass
class WriteResult:
    written: int
    skipped: List[Tuple[str, str]]      # (source, reason)
    out_dir: Path


def load_manifest(dataset_dir: Path) -> Optional[dict]:
    try:
        data = json.loads((Path(dataset_dir) / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _num(v: float):
    return int(v) if float(v).is_integer() else v


def _manifest_files(manifest: Optional[dict]) -> List[str]:
    """Names of the image and .txt files a saved manifest says this dataset wrote."""
    names = []
    for entry in (manifest or {}).get("items", []):
        name = entry.get("output")
        if name:
            names += [Path(name).name, Path(name).stem + ".txt"]
    return names


def output_conflicts(items: List[DatasetItem], settings: DatasetSettings) -> List[Path]:
    """Files a write would overwrite that this dataset didn't write: any NNNN.* that the
    ticked items will be numbered into and the saved manifest doesn't list."""
    out = Path(settings.output_root) / settings.name
    if not out.is_dir():
        return []
    stems = {f"{n:04d}" for n in range(1, sum(1 for i in items if i.ticked) + 1)}
    ours = {n.lower() for n in _manifest_files(load_manifest(out))}
    return sorted(p for p in out.iterdir()
                  if p.is_file() and p.stem in stems and p.name.lower() not in ours)


def write_dataset(items: List[DatasetItem], settings: DatasetSettings,
                  captions: Dict[str, Composed],
                  progress: Optional[Callable[[int, int, str], None]] = None) -> WriteResult:
    """Write ticked items as numbered image + .txt pairs plus dataset.json.
    Raises FlaggedCaptions while a ticked caption is flagged, and OutputConflict while a
    numbered file this dataset didn't write is in the way — both before touching disk."""
    flagged = [i for i in items if i.ticked and captions.get(i.source) is not None
               and captions[i.source].flags]
    if flagged:
        raise FlaggedCaptions(flagged)
    conflicts = output_conflicts(items, settings)
    if conflicts:
        raise OutputConflict(conflicts)

    out = Path(settings.output_root) / settings.name
    out.mkdir(parents=True, exist_ok=True)
    for name in _manifest_files(load_manifest(out)):
        (out / name).unlink(missing_ok=True)

    ticked = [i for i in items if i.ticked]
    outputs: Dict[str, str] = {}
    skipped: List[Tuple[str, str]] = []
    try:
        for done, item in enumerate(ticked, 1):
            if progress:
                progress(done, len(ticked), item.source)
            stem = out / f"{len(outputs) + 1:04d}"
            try:
                if item.crop is None and _orientation(item.source) in (None, 1):
                    dest = stem.with_suffix(Path(item.source).suffix.lower())
                    shutil.copy2(item.source, dest)
                else:
                    orig, _upright = open_oriented(Path(item.source))
                    dest = save_with_metadata(prepare_image(Path(item.source), item.crop), orig, stem)
                composed = captions.get(item.source)
                dest.with_suffix(".txt").write_bytes((composed.text if composed else "").encode("utf-8"))
            except Exception as exc:      # one bad image must not sink the run
                for leftover in out.glob(f"{stem.name}.*"):
                    leftover.unlink(missing_ok=True)
                skipped.append((item.source, str(exc) or type(exc).__name__))
                continue
            outputs[item.source] = dest.name
    finally:
        manifest = {
            "settings": asdict(settings),
            "items": [{
                "source": i.source,
                "output": outputs.get(i.source),
                "pixel": i.pixel,
                "crop": [_num(i.crop.x), _num(i.crop.y), _num(i.crop.w), _num(i.crop.h)] if i.crop else None,
                "crop_preset": i.crop_preset,
                "crop_pixel": i.crop_pixel,
                "tags": [[t, c] for t, c in i.tags] if i.tags is not None else None,
                "sentence": i.sentence,
                "final": captions[i.source].text if i.source in captions else None,
                "edited": i.edited,
                "ticked": i.ticked,
            } for i in items],
        }
        (out / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return WriteResult(len(outputs), skipped, out)


def _orientation(path: str) -> Optional[int]:
    """EXIF orientation tag of the file, None when absent (header read only)."""
    with Image.open(path) as im:
        return im.getexif().get(0x0112)


def apply_manifest(items: List[DatasetItem], manifest: dict, dataset_dir: Path) -> None:
    """Restore per-image choices from a saved manifest; a .txt changed outside the app wins.
    The saved model output comes back too while the source still has the same pixels."""
    by_source = {e.get("source"): e for e in manifest.get("items", [])}
    for item in items:
        entry = by_source.get(item.source)
        if entry is None:
            continue
        item.ticked = bool(entry.get("ticked", item.ticked))
        crop = entry.get("crop")
        item.crop = CropRect(*crop) if crop else None
        item.crop_preset = entry.get("crop_preset")
        item.crop_pixel = entry.get("crop_pixel")
        item.edited = entry.get("edited")
        if item.pixel and entry.get("pixel") == item.pixel:
            tags = entry.get("tags")
            if tags is not None:
                item.tags = [(t, c) for t, c in tags]
            if entry.get("sentence") is not None:
                item.sentence = entry["sentence"]
        output = entry.get("output")
        if output:
            txt = Path(dataset_dir) / (Path(output).stem + ".txt")
            try:
                text = txt.read_bytes().decode("utf-8-sig")
            except (OSError, UnicodeDecodeError):
                continue
            final = entry.get("final")
            if final is None or text.rstrip("\r\n") != final.rstrip("\r\n"):
                item.edited = text
