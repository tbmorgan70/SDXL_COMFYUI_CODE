"""Dataset Builder: caption composition, style rules, image prep, dataset names.

UI-free. Later steps add items, badges, manifest and writing to this module.
"""
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from PIL import Image

from core.prompt_scrubber import PromptScrubber, _tidy
from sorters.crop_tool import CropRect, open_oriented, workable

CAPTION_FORMATS = ("tags+sentence", "tags", "sentence")
TEXT_MARKS = ("watermark", "signature", "text", "logo", "artist name", "web address")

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
        result = scrub.scrub(style.scrub(tag).text)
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
    img = workable(open_oriented(path)[1]).convert("RGB")
    if rect is not None:
        left, top = round(rect.x), round(rect.y)
        img = img.crop((left, top, left + round(rect.w), top + round(rect.h)))
    return img


def safe_dataset_name(name: str) -> Optional[str]:
    """The name trimmed, or None if it can't be a Windows folder name."""
    name = name.strip()
    if not name or name.endswith(".") or _BAD_NAME_CHARS.search(name):
        return None
    if name.split(".")[0].strip().upper() in _RESERVED_NAMES:
        return None
    return name
