import sys
from pathlib import Path

import pytest
from PIL import Image

SORTER = Path(__file__).resolve().parent.parent / "sorter"
sys.path.insert(0, str(SORTER))

from core.prompt_scrubber import PromptScrubber, parse_rules  # noqa: E402
from sorters.crop_tool import CropRect  # noqa: E402
from sorters.dataset_builder import (  # noqa: E402
    compose_caption, ensure_style_rules, mentions_text_marks, prepare_image, safe_dataset_name,
)

STYLE_RULES = "vintage => (remove)\nillustration => (remove)\nrealistic => (remove)\n" \
    "re:^an? (vintage )?(illustration|painting|drawing) (of|from) [^,]*?about => (remove)"
SCRUB_RULES = "teen girl => young woman\nteen => (flag)"
style = PromptScrubber(*parse_rules(STYLE_RULES))
scrub = PromptScrubber(*parse_rules(SCRUB_RULES))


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
    ds = tmp_path / "ds"
    ds.mkdir()
    p = ensure_style_rules(ds, tmp_path)
    assert p == ds / "style_rules.txt" and "vintage" in p.read_text(encoding="utf-8")
    p.write_text("mine\n", encoding="utf-8")
    assert ensure_style_rules(ds, tmp_path).read_text(encoding="utf-8") == "mine\n"


def test_prepare_image_cmyk_16bit_and_exif(tmp_path):
    cmyk = tmp_path / "cmyk.jpg"
    Image.new("CMYK", (16, 16), (10, 20, 30, 40)).save(cmyk)
    png16 = tmp_path / "g16.png"
    Image.new("I;16", (16, 16), 40000).save(png16)
    rotated = tmp_path / "rot.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (40, 20), (200, 50, 50)).save(rotated, exif=exif)

    assert prepare_image(cmyk).mode == "RGB"
    assert prepare_image(png16).mode == "RGB"
    assert prepare_image(rotated).size == (20, 40)
    assert prepare_image(rotated, CropRect(0, 0, 20, 20)).size == (20, 20)


@pytest.mark.parametrize("name,ok", [("David Wright pinups", "David Wright pinups"), ("a:b", None),
    ("name?", None), ("trail. ", None), ("CON", None), ("", None), ("  ok  ", "ok")])
def test_safe_dataset_name(name, ok):
    assert safe_dataset_name(name) == ok
