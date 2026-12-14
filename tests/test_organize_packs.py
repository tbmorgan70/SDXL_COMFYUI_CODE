import csv
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "modular_builder"))
sys.path.insert(0, str(REPO / "modular_builder" / "tools"))

from organize_packs import ReviewRow, guess_slot_theme, propose, write_review  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("name,expected", [
    ("cat_outfit_goth.csv", ("outfit", "goth", "", [], "")),
    ("cat_novaskyrift_outfit_og.csv", ("outfit", "nova", "og", [], "")),
    ("cat__miami_pose.csv", ("pose", "miami", "", [], "")),
    ("cat__miami_jewlery.csv", ("jewelry", "miami", "", [], "")),
    ("cat_courtesan _skin.csv", ("skin", "courtesan", "", [], "")),
    ("cat_vintage_fashion_hair_makeup.csv", ("hairmakeup", "vintage", "fashion", [], "")),
    ("cat_clothing_goth_nsfw.csv", ("outfit", "goth", "", ["nsfw"], "")),
    ("cat_abstract_horizon_treatments.csv", ("", "abstract", "horizon-treatments", [], "needs slot")),
    ("cat_bodytype_generic_PG13.csv", ("bodytype", "generic", "", ["pg13"], "")),
    ("cat_hair_generic.csv", ("hair", "generic", "", [], "")),
    ("cat_hair_makeup_nova_obsidian.csv", ("hairmakeup", "nova", "obsidian", [], "")),
    ("cat_camera.csv", ("camera", "generic", "", [], "")),
    ("combine_relabel/x_cat_bodytype_ultra1.csv", ("bodytype", "ultra1", "", [], "")),
    ("cat__miami_colors.csv", ("palette", "miami", "", [], "")),
    ("cat__miami_outfits.csv", ("outfit", "miami", "", [], "")),
    ("cat_miami__settings.csv", ("setting", "miami", "", [], "")),
    ("cat_novaskyrift_specialdetails_obsidian.csv", ("details", "nova", "obsidian", [], "")),
])
def test_guess_slot_theme(name, expected):
    assert guess_slot_theme(name) == expected


def test_guess_xcards():
    assert guess_slot_theme("xcards_aio_categories/2G_Girl/Hair/Colors/blonde.csv") == \
        ("hair", "xcards", "colors-blonde", ["xcards"], "")
    assert guess_slot_theme("xcards_aio_categories/9B_BDSM/gear.csv")[3] == ["xcards", "nsfw"]
    slot, theme, variant, tags, note = guess_slot_theme("xcards_aio_categories/Modifiers/x.csv")
    assert (slot, theme, variant, note) == ("", "xcards", "modifiers-x", "needs slot")


def test_guess_xcards_drops_repeated_folder_words_from_stem():
    assert guess_slot_theme(
        "xcards_aio_categories/6E_AltCulture/Piercing/placement/cat_piercing_placement_nipple.csv"
    ) == ("style", "xcards", "piercing-placement-nipple", ["xcards"], "")


def test_guess_xcards_bdsm_and_randomizer_slots():
    assert guess_slot_theme("xcards_aio_categories/9B_BDSM/Loc/cat_loc_bed.csv")[:3] == ("setting", "xcards", "bed")
    assert guess_slot_theme("xcards_aio_categories/9B_BDSM/Outfit/Mod/cat_outfit_mod_apron.csv")[:3] == \
        ("outfit", "xcards", "mod-apron")
    assert guess_slot_theme("xcards_aio_categories/7R_Randomizer/cat_randomizer_mixed.csv")[0] == "action"


def test_guess_xcards_unmapped_falls_back_to_slot_word_in_name():
    assert guess_slot_theme("xcards_aio_categories/Modifiers/Halloween/cat_halloween_lighting.csv")[:3] == \
        ("lighting", "xcards", "modifiers-halloween-lighting")
    assert guess_slot_theme("xcards_aio_categories/9B_BDSM/Pose/cat_pose_simple.csv")[0] == "pose"


def test_guess_xcards_variant_capped_at_40():
    variant = guess_slot_theme("xcards_aio_categories/4P_Pose/" + "a" * 60 + ".csv")[2]
    assert len(variant) <= 40 and not variant.endswith("-")


def test_propose_counts_headerless_first_piece(tmp_path):
    _write(tmp_path / "cat_pose_generic.csv", "a\nb\n")
    _write(tmp_path / "cat_hair_generic.csv", "prompt_piece\na\nb\n")
    rows = {r.source: r for r in propose(tmp_path)}
    assert rows["cat_pose_generic.csv"].pieces == 2
    assert rows["cat_hair_generic.csv"].pieces == 2


def test_propose_marks_duplicates(tmp_path):
    _write(tmp_path / "cat_outfit_nova.csv", "prompt_piece\nx\ny\n")
    _write(tmp_path / "cat_outfit_nova_obsidian.csv", "x\ny\n")
    rows = {r.source: r for r in propose(tmp_path)}
    assert rows["cat_outfit_nova.csv"].action == "keep"
    dup = rows["cat_outfit_nova_obsidian.csv"]
    assert dup.action == "skip" and dup.duplicate_of == "cat_outfit_nova.csv"


def test_propose_skips_empty_files(tmp_path):
    _write(tmp_path / "cat_pose_generic.csv", "prompt_piece\n\n")
    row = propose(tmp_path)[0]
    assert row.action == "skip" and "empty" in row.note


def test_propose_renames_collisions(tmp_path):
    _write(tmp_path / "cat_outfit_nova.csv", "a\n")
    _write(tmp_path / "cat_novaskyrift_outfit.csv", "b\n")
    rows = {r.source: r for r in propose(tmp_path)}
    first = rows["cat_novaskyrift_outfit.csv"]
    second = rows["cat_outfit_nova.csv"]
    assert (first.slot, first.theme, first.variant) == ("outfit", "nova", "")
    assert (second.slot, second.theme, second.variant) == ("outfit", "nova", "2")
    assert "collides with cat_novaskyrift_outfit.csv" in second.note
    assert second.action == "keep"


def test_propose_collision_prefers_tag_as_variant(tmp_path):
    _write(tmp_path / "cat_accessories_space.csv", "a\n")
    _write(tmp_path / "cat_accessories_space_nsfw.csv", "b\n")
    row = {r.source: r for r in propose(tmp_path)}["cat_accessories_space_nsfw.csv"]
    assert (row.slot, row.theme, row.variant, row.tags) == ("accessories", "space", "nsfw", ["nsfw"])


def test_propose_walks_subfolders(tmp_path):
    _write(tmp_path / "xcards_aio_categories" / "4P_Pose" / "sitting.csv", "sit\n")
    rows = propose(tmp_path)
    assert rows[0].source == "xcards_aio_categories/4P_Pose/sitting.csv"
    assert rows[0].slot == "pose"


def test_write_review_has_bom_and_columns(tmp_path):
    out = tmp_path / "review.csv"
    write_review([ReviewRow("a.csv", 3, "pose", "miami", "", ["nsfw", "x"], "keep", "", "")], out)
    data = out.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(data.decode("utf-8-sig").splitlines()))
    assert rows[0] == ["source", "pieces", "slot", "theme", "variant", "tags", "action", "duplicate_of", "note"]
    assert rows[1] == ["a.csv", "3", "pose", "miami", "", "nsfw, x", "keep", "", ""]
