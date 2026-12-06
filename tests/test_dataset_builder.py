import sys
from pathlib import Path

import pytest
from PIL import Image

SORTER = Path(__file__).resolve().parent.parent / "sorter"
sys.path.insert(0, str(SORTER))

from core.prompt_scrubber import PromptScrubber, parse_rules  # noqa: E402
from core.image_index import ImageIndex, ImageRow  # noqa: E402
from sorters.crop_tool import CropRect  # noqa: E402
from sorters.duplicate_finder import DupSet, find_sets  # noqa: E402
from sorters.dataset_builder import (  # noqa: E402
    Composed, DatasetItem, badges, build_items, compose_caption, ensure_style_rules, mentions_text_marks, prepare_image, safe_dataset_name,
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


def test_identical_copies_share_cache_and_one_is_ticked(tmp_path):
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        Image.new("RGB", (64, 64), (200, 10, 10)).save(tmp_path / d / "x.png")
    folders = [str(tmp_path / "a"), str(tmp_path / "b")]
    idx = ImageIndex(str(tmp_path / "idx.db"))
    idx.scan(folders)
    rows = idx.rows(folders)
    certain, probable = find_sets(rows, "Normal", idx.not_duplicate_pairs())
    a, b = build_items(rows, certain, probable)
    assert a.pixel == b.pixel
    assert [a.ticked, b.ticked].count(True) == 1
    loser = a if not a.ticked else b
    assert loser.dup_kind == "near" and loser.dup_of in (a.source, b.source)


def _row(path, dhash):
    return ImageRow(path, "r", 1, 0.0, 100, 100, "f" + path, "p" + path, dhash, False, None)


def test_near_vs_similar_ticks():
    k, e1, e2 = _row("K", 0), _row("E1", 0b11), _row("E2", 0b11111)
    items = {i.source: i for i in build_items([k, e1, e2], [], [DupSet("probable", k, [e1, e2], 5, False)])}
    assert items["K"].ticked and items["K"].dup_kind is None
    assert not items["E1"].ticked and items["E1"].dup_kind == "near"
    assert items["E2"].ticked and items["E2"].dup_kind == "similar"
    assert items["E2"].dup_of == "K"


def test_items_sorted_naturally_by_folder_then_name():
    rows = [_row("d/img10.png", 1), _row("d/img2.png", 2), _row("c/z.png", 3)]
    assert [i.source for i in build_items(rows, [], [])] == ["c/z.png", "d/img2.png", "d/img10.png"]


def test_badges():
    it = DatasetItem(source="x.png", pixel="p", width=832, height=1216, has_meta=True)
    assert badges(it, None) == ["generated"]
    it.width, it.height = 700, 1000
    assert "small" in badges(it, None)
    it.crop = CropRect(0, 0, 1000, 1000)
    it.width, it.height = 3000, 3000
    assert "small" not in badges(it, None)
    it.tags = [("watermark", 0.9)]
    assert "watermark" in badges(it, None)
    assert badges(it, Composed("t, teen", ["teen"]))[0] == "flagged"
    it.stale = True
    it.dup_kind = "similar"
    assert badges(it, None) == ["similar", "watermark", "stale", "generated"]


def test_unreadable_file_listed_unticked_with_error():
    items = build_items([], [], [], errors=[("bad.png", "cannot identify image file")])
    assert items[0].error and not items[0].ticked and badges(items[0], None)[0] == "error"
