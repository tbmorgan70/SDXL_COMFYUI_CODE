import json
import re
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
    Composed, DatasetItem, DatasetSettings, FlaggedCaptions, OutputConflict, output_conflicts, is_inside, apply_manifest, load_manifest, write_dataset, badges, build_items, compose_caption, ensure_style_rules, mentions_text_marks, prepare_image, safe_dataset_name,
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


@pytest.mark.parametrize("sentence, expected", [
    ("A vintage illustration of a woman on a bed.", "a woman on a bed."),
    ("A retro poster showing a motel at night.", "a motel at night."),
    ("An oil painting of a woman reading.", "a woman reading."),
    ("An illustration depicting a diner.", "a diner."),
    ("A vintage pin-up illustration of a woman in a red dress.", "a woman in a red dress."),
    ("A watercolor painting of a lake.", "a lake."),
    ("A vintage illustration from a profile camera angle about a woman reclining on a bed.",
     "a woman reclining on a bed."),
    ("A vintage illustration of a woman about to dive into a pool.",
     "a woman about to dive into a pool."),
    # real PromptGen openings (Sirens pin-up set)
    ("A vintage pin-up illustration from the 1950s, featuring a voluptuous woman in a black dress.",
     "a voluptuous woman in a black dress."),
    ("A vintage pin-up style illustration from the side, featuring a woman in a provocative pose.",
     "a woman in a provocative pose."),
    ("A photo-realistic depiction of a woman reclining on a bed, wearing a black lace dress.",
     "a woman reclining on a bed, wearing a black lace dress."),
    ("A vintage pin-up illustration from a portrait camera angle, featuring a seductive woman "
     "sitting on a bed. the overall style is reminiscent of the 1950s, with bold lines.",
     "a seductive woman sitting on a bed."),
    ("A portrait of a woman in a relaxed pose, painted in a realistic style with vibrant colors. "
     "her lips are painted a deep red. the background of the painting is a mix of warm tones.",
     "a woman in a relaxed pose. her lips are painted a deep red. "
     "the background of the image is a mix of warm tones."),
    ("A portrait of a woman in a red dress. the image has a vintage, pop art style, with bold lines.",
     "a woman in a red dress."),
    ("A vintage pin-up illustration from a side camera angle about a stylized illustration of a woman "
     "in a provocative pose.", "a woman in a provocative pose."),
    ("A vintage illustration from the side, depicting a woman reclining on a bed. the overall style "
     "of the illustration is reminiscent of the 1950s, with a focus on the woman's pose.",
     "a woman reclining on a bed."),
    ("her lips are painted with red lipstick.", "her lips are painted with red lipstick."),
    ("she has blonde hair styled in loose curls and a stylish hat.",
     "she has blonde hair styled in loose curls and a stylish hat."),
])
def test_default_style_rules_strip_style_openings(sentence, expected):
    style_rules = PromptScrubber.from_file(SORTER / "style_rules.default.txt")
    assert style_rules.errors == []
    empty = PromptScrubber(*parse_rules(""))
    assert compose_caption([], sentence, "sentence", "", style_rules, empty).text == expected


REAL_SENTENCES = Path(__file__).parent / "data" / "promptgen_pinup_sentences.json"
FRAGMENTS = re.compile(r"\bA from\b|\bof the is\b|\bare with\b|\bphoto- |\bstylized of\b|\bin an? style\b|"
                       r"\ban? (?:of|from|style)\b|,\s*pop,", re.IGNORECASE)
STYLE_WORDS = re.compile(r"\b(?:vintage|illustration|painting|pin-?up|retro|realistic|art style|"
                         r"reminiscent)\b", re.IGNORECASE)


def test_default_style_rules_leave_no_fragments_in_real_captions():
    style_rules = PromptScrubber.from_file(SORTER / "style_rules.default.txt")
    empty = PromptScrubber(*parse_rules(""))
    sentences = json.loads(REAL_SENTENCES.read_text(encoding="utf-8"))
    assert len(sentences) == 20
    for n, sentence in enumerate(sentences, 1):
        text = compose_caption([], sentence, "sentence", "", style_rules, empty).text
        assert not FRAGMENTS.search(text), (n, FRAGMENTS.search(text).group(0), text)
        assert not STYLE_WORDS.search(text), (n, STYLE_WORDS.search(text).group(0), text)
        assert text[:1].islower() and len(text) > 100, (n, text)


def test_tags_changed_by_style_rules_are_dropped():
    style_rules = PromptScrubber.from_file(SORTER / "style_rules.default.txt")
    empty = PromptScrubber(*parse_rules(""))
    out = compose_caption(["retro artstyle", "1girl", "illustration", "pop art", "hat"], "", "tags",
                          "", style_rules, empty)
    assert out.text == "1girl, hat"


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
    assert abs(prepare_image(png16).getpixel((0, 0))[0] - 156) <= 2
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


def test_prepare_image_clamps_overshooting_crop(tmp_path):
    p = tmp_path / "a.png"
    Image.new("RGB", (100, 80), (10, 200, 10)).save(p)
    img = prepare_image(p, CropRect(90, 70, 50, 50))
    assert img.size == (10, 10)
    assert img.getpixel((9, 9)) == (10, 200, 10)
    assert prepare_image(p, CropRect(-5, -5, 20, 20)).size == (15, 15)
    assert prepare_image(p, CropRect(150, 150, 20, 20)).size[0] >= 1


def test_prepare_image_composites_alpha_onto_white(tmp_path):
    rgba = tmp_path / "rgba.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(rgba)
    la = tmp_path / "la.png"
    Image.new("LA", (4, 4), (0, 0)).save(la)
    pal = tmp_path / "pal.png"
    Image.new("P", (4, 4), 0).save(pal, transparency=0)
    for p in (rgba, la, pal):
        assert prepare_image(p).getpixel((1, 1)) == (255, 255, 255), p.name
    half = tmp_path / "half.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 128)).save(half)
    assert 120 <= prepare_image(half).getpixel((1, 1))[0] <= 135


# ---- manifest and writing ----

def _make(tmp_path, specs=(("a.png", "PNG", (64, 64)), ("b.jpg", "JPEG", (64, 48)))):
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    items, caps = [], {}
    for i, (name, fmt, size) in enumerate(specs):
        path = src / name
        Image.new("RGB", size, (30 * (i + 1), 90, 150)).save(path, fmt)
        it = DatasetItem(str(path), "pix%d" % i, size[0], size[1], False)
        items.append(it)
        caps[it.source] = Composed("trig, caption %d" % i, [])
    settings = DatasetSettings(name="ds", output_root=str(tmp_path / "out"), trigger="trig")
    return items, settings, caps


def test_settings_defaults():
    s = DatasetSettings(name="n", output_root="r")
    assert (s.caption_format, s.tagger, s.wd_threshold) == ("tags+sentence", "promptgen", 0.35)
    assert s.promptgen_dir == r"D:\ComfyUI_windows_portable\ComfyUI\models\LLM\Florence-2-large-PromptGen-v2.0"


def test_write_creates_pairs_and_manifest(tmp_path):
    items, settings, captions = _make(tmp_path)
    items[0].tags, items[0].sentence = [("cat", 0.9)], "A cat."
    res = write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    assert res.written == 2 and res.skipped == [] and res.out_dir == out
    assert sorted(p.name for p in out.iterdir()) == ["0001.png", "0001.txt", "0002.jpg", "0002.txt", "dataset.json"]
    assert (out / "0001.txt").read_bytes() == captions[items[0].source].text.encode("utf-8")
    m = json.loads((out / "dataset.json").read_text(encoding="utf-8"))
    assert m["settings"]["trigger"] == settings.trigger
    assert m["items"][0]["source"] == items[0].source and m["items"][0]["output"] == "0001.png"
    for k in ("pixel", "crop", "crop_preset", "tags", "sentence", "final", "edited", "ticked"):
        assert k in m["items"][0]
    assert m["items"][0]["final"] == captions[items[0].source].text


def test_unticked_not_written_but_kept_in_manifest(tmp_path):
    items, settings, captions = _make(tmp_path)
    items[0].ticked = False
    res = write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    assert res.written == 1
    assert sorted(p.name for p in out.iterdir()) == ["0001.jpg", "0001.txt", "dataset.json"]
    m = json.loads((out / "dataset.json").read_text(encoding="utf-8"))
    assert m["items"][0]["ticked"] is False and m["items"][0]["output"] is None
    assert m["items"][1]["output"] == "0001.jpg"


def test_crop_written_at_source_resolution(tmp_path):
    items, settings, captions = _make(tmp_path, (("big.jpg", "JPEG", (2000, 3000)),))
    items[0].crop = CropRect(100, 100, 800, 1200)
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    with Image.open(out / "0001.jpg") as im:
        assert im.size == (800, 1200) and im.format == "JPEG"
    m = json.loads((out / "dataset.json").read_text(encoding="utf-8"))
    assert m["items"][0]["crop"] == [100, 100, 800, 1200]


def test_flagged_ticked_item_blocks_write(tmp_path):
    items, settings, captions = _make(tmp_path)
    with pytest.raises(FlaggedCaptions) as e:
        write_dataset(items, settings, {**captions, items[0].source: Composed("t, teen", ["teen"])})
    assert e.value.items == [items[0]]
    assert not (Path(settings.output_root) / settings.name).exists()


def test_flagged_unticked_item_does_not_block(tmp_path):
    items, settings, captions = _make(tmp_path)
    items[0].ticked = False
    assert write_dataset(items, settings, {**captions, items[0].source: Composed("t", ["teen"])}).written == 1


def test_rewrite_replaces_only_manifest_files(tmp_path):
    items, settings, captions = _make(tmp_path)
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    (out / "notes.txt").write_text("mine", encoding="utf-8")
    items[1].ticked = False
    write_dataset(items, settings, captions)
    assert (out / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert not (out / "0002.jpg").exists() and not (out / "0002.txt").exists()
    assert (out / "0001.png").exists()


def test_write_refuses_to_overwrite_files_it_did_not_write(tmp_path):
    items, settings, captions = _make(tmp_path)
    out = Path(settings.output_root) / settings.name
    out.mkdir(parents=True)
    mine = out / "0001.png"
    mine.write_bytes(b"my own picture")
    assert output_conflicts(items, settings) == [mine]
    with pytest.raises(OutputConflict) as e:
        write_dataset(items, settings, captions)
    assert e.value.paths == [mine] and "0001.png" in str(e.value)
    assert mine.read_bytes() == b"my own picture"
    assert sorted(p.name for p in out.iterdir()) == ["0001.png"]


def test_rewrite_refuses_a_new_number_that_holds_the_users_file(tmp_path):
    items, settings, captions = _make(tmp_path)
    items[1].ticked = False
    write_dataset(items, settings, captions)            # wrote 0001 only
    out = Path(settings.output_root) / settings.name
    (out / "0002.txt").write_text("my notes", encoding="utf-8")
    items[1].ticked = True
    assert output_conflicts(items, settings) == [out / "0002.txt"]
    with pytest.raises(OutputConflict):
        write_dataset(items, settings, captions)
    assert (out / "0001.png").exists() and (out / "0001.txt").exists()   # nothing removed either
    assert (out / "0002.txt").read_text(encoding="utf-8") == "my notes"


def test_is_inside_matches_folder_and_below_only():
    ds = Path(r"C:\pics\out\mychar")
    assert is_inside(r"c:\PICS\out\MyChar\0001.png", ds)
    assert is_inside(r"C:\pics\out\mychar", ds)
    assert not is_inside(r"C:\pics\out\mychar2\0001.png", ds)
    assert not is_inside(r"C:\pics\a.png", ds)


def test_write_skips_vanished_source(tmp_path):
    items, settings, captions = _make(tmp_path)
    Path(items[0].source).unlink()
    res = write_dataset(items, settings, captions)
    assert res.written == len([i for i in items if i.ticked]) - 1
    assert res.skipped[0][0] == items[0].source
    out = Path(settings.output_root) / settings.name
    assert (out / "0001.jpg").exists()


def test_reopen_restores_state(tmp_path):
    items, settings, captions = _make(tmp_path)
    items[0].crop, items[0].crop_preset, items[0].crop_pixel = CropRect(1, 2, 30, 40), "1:1", "cp"
    items[1].ticked = False
    items[1].edited = "my words"
    captions[items[1].source] = Composed("my words", [])
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    fresh = [DatasetItem(i.source, i.pixel, i.width, i.height, False) for i in items]
    apply_manifest(fresh, load_manifest(out), out)
    assert fresh[0].crop == CropRect(1, 2, 30, 40)
    assert (fresh[0].crop_preset, fresh[0].crop_pixel, fresh[0].ticked) == ("1:1", "cp", True)
    assert fresh[1].edited == "my words" and fresh[1].ticked is False


def test_reopen_picks_up_external_txt_edits(tmp_path):
    items, settings, captions = _make(tmp_path)
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    (out / "0001.txt").write_text("edited in taggui", encoding="utf-8")
    fresh = [DatasetItem(i.source, i.pixel, i.width, i.height, False) for i in items]
    apply_manifest(fresh, load_manifest(out), out)
    assert fresh[0].edited == "edited in taggui"
    assert fresh[1].edited is None


def test_reopen_restores_model_output_for_the_same_pixels(tmp_path):
    items, settings, captions = _make(tmp_path)
    items[0].tags, items[0].sentence = [("1girl", None), ("hat", 0.5)], "a woman"
    items[0].crop, items[0].crop_pixel = CropRect(0, 0, 32, 32), "cp"
    items[1].tags, items[1].sentence = [("cat", None)], "a cat"
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    fresh = [DatasetItem(i.source, i.pixel, i.width, i.height, False) for i in items]
    fresh[1].pixel = "changed since"                  # the file was replaced: its old captions don't apply
    apply_manifest(fresh, load_manifest(out), out)
    assert fresh[0].tags == [("1girl", None), ("hat", 0.5)] and fresh[0].sentence == "a woman"
    assert fresh[0].crop_pixel == "cp"
    assert fresh[1].tags is None and fresh[1].sentence is None
    assert fresh[0].edited is None


def test_reopen_ignores_bom_and_trailing_newline_from_other_editors(tmp_path):
    items, settings, captions = _make(tmp_path)
    write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    (out / "0001.txt").write_bytes(b"\xef\xbb\xbf" + captions[items[0].source].text.encode("utf-8") + b"\r\n")
    fresh = [DatasetItem(i.source, i.pixel, i.width, i.height, False) for i in items]
    apply_manifest(fresh, load_manifest(out), out)
    assert fresh[0].edited is None


def test_load_manifest_missing_or_corrupt(tmp_path):
    assert load_manifest(tmp_path) is None
    (tmp_path / "dataset.json").write_text("{nope", encoding="utf-8")
    assert load_manifest(tmp_path) is None


def test_one_failing_item_does_not_sink_the_run(tmp_path, monkeypatch):
    import sorters.dataset_builder as db
    items, settings, captions = _make(tmp_path, (("a.png", "PNG", (64, 64)),
        ("b.jpg", "JPEG", (64, 48)), ("c.png", "PNG", (32, 32))))
    write_dataset(items, settings, captions)        # earlier run leaves outputs behind
    items[1].crop = CropRect(0, 0, 20, 20)
    real = db.save_with_metadata

    def boom(img, src, stem):
        if img.size == (20, 20):
            Path(str(stem) + ".jpg").write_bytes(b"partial")
            raise MemoryError("too big")
        return real(img, src, stem)
    monkeypatch.setattr(db, "save_with_metadata", boom)
    res = write_dataset(items, settings, captions)
    out = Path(settings.output_root) / settings.name
    assert res.written == 2 and [s for s, _ in res.skipped] == [items[1].source]
    m = json.loads((out / "dataset.json").read_text(encoding="utf-8"))
    listed = sorted(e["output"] for e in m["items"] if e["output"])
    assert listed == ["0001.png", "0002.png"]
    on_disk = sorted(p.name for p in out.iterdir() if p.suffix != ".txt" and p.name != "dataset.json")
    assert on_disk == listed
    assert sorted(p.name for p in out.glob("*.txt")) == ["0001.txt", "0002.txt"]


def test_exif_rotated_uncropped_is_written_upright(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (40, 20), (200, 50, 50)).save(src / "r.jpg", exif=exif)
    items = [DatasetItem(str(src / "r.jpg"), "p", 20, 40, False)]
    settings = DatasetSettings(name="ds", output_root=str(tmp_path / "out"))
    write_dataset(items, settings, {items[0].source: Composed("x", [])})
    with Image.open(Path(settings.output_root) / "ds" / "0001.jpg") as im:
        assert im.size == (20, 40)
        assert im.getexif().get(0x0112, 1) == 1
