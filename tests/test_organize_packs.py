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


# --- Task 3: apply -------------------------------------------------------------------------------

from organize_packs import apply, read_review, validate  # noqa: E402


def _row(source, slot="pose", theme="generic", variant="", tags=None, action="keep", pieces=1):
    return ReviewRow(source, pieces, slot, theme, variant, tags or [], action, "", "")


def test_apply_writes_pack_with_header_and_tags(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "cat_pose_generic.csv", "a\nb\na\n")
    result = apply([_row("cat_pose_generic.csv", tags=["nsfw"])], cats, packs)
    out = (packs / "pose" / "generic.csv").read_bytes().decode("utf-8")
    assert out == "prompt_piece\n# tags: nsfw\na\nb\n"
    assert result == {"packs_written": 1, "pieces_in": 3, "pieces_out": 2}


def test_apply_variant_in_filename(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "a.csv", "x\n")
    apply([_row("a.csv", slot="outfit", theme="nova", variant="og")], cats, packs)
    assert (packs / "outfit" / "nova.og.csv").exists()


def test_apply_merge_unions_pieces_and_tags(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "a.csv", "x\ny\n")
    _write(cats / "b.csv", "y\nz\n")
    rows = [_row("a.csv", tags=["sfw"]), _row("b.csv", tags=["nsfw"], action="merge")]
    apply(rows, cats, packs)
    out = (packs / "pose" / "generic.csv").read_text(encoding="utf-8")
    assert out == "prompt_piece\n# tags: sfw, nsfw\nx\ny\nz\n"


def test_apply_skips_skip_rows(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "a.csv", "x\n")
    apply([_row("a.csv", action="skip", slot="")], cats, packs)
    assert not list(packs.rglob("*.csv"))


def test_validate_rejects_missing_slot_and_double_target():
    errors = validate([_row("a.csv", slot=""), _row("b.csv"), _row("c.csv")])
    assert any("a.csv" in e and "slot" in e for e in errors)
    assert any("c.csv" in e and "b.csv" in e for e in errors)


def test_validate_rejects_bad_names_and_actions():
    errors = validate([_row("a.csv", theme="Nova Og"), _row("b.csv", theme="x", action="maybe")])
    assert any("a.csv" in e and "theme" in e for e in errors)
    assert any("b.csv" in e and "action" in e for e in errors)


def test_validate_merge_needs_a_keep_row():
    errors = validate([_row("a.csv", action="merge")])
    assert any("a.csv" in e and "merge" in e for e in errors)


def test_apply_refuses_invalid_rows(tmp_path):
    with pytest.raises(SystemExit):
        apply([_row("a.csv", slot="")], tmp_path / "categories", tmp_path / "packs")


def test_apply_refuses_foreign_files_without_force(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "a.csv", "x\n")
    _write(packs / "outfit" / "hand_made.csv", "mine\n")
    with pytest.raises(SystemExit) as exc:
        apply([_row("a.csv")], cats, packs)
    assert "hand_made.csv" in str(exc.value)
    assert (packs / "outfit" / "hand_made.csv").exists()
    apply([_row("a.csv")], cats, packs, force=True)
    assert not (packs / "outfit" / "hand_made.csv").exists()
    assert (packs / "pose" / "generic.csv").exists()


def test_apply_rerun_over_its_own_output_is_allowed(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "a.csv", "x\n")
    apply([_row("a.csv")], cats, packs)
    apply([_row("a.csv")], cats, packs)
    assert (packs / "pose" / "generic.csv").exists()


def test_apply_never_touches_categories(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "a.csv", "x\ny\n")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in cats.rglob("*")}
    apply([_row("a.csv")], cats, packs)
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in cats.rglob("*")} == before


def test_read_review_cp1252(tmp_path):
    path = tmp_path / "review.csv"
    path.write_bytes(
        "source,pieces,slot,theme,variant,tags,action,duplicate_of,note\r\n"
        "caf\xe9.csv,2,pose,generic,,nsfw,keep,,\r\n".encode("cp1252")
    )
    rows = read_review(path)
    assert rows[0].source == "café.csv" and rows[0].tags == ["nsfw"] and rows[0].pieces == 2


def test_roundtrip_propose_review_apply(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "cat_outfit_nova.csv", "a\nb\n")
    _write(cats / "cat_outfit_nova_og.csv", "prompt_piece\nc\n")
    _write(cats / "cat_outfit_nova_copy.csv", "a\nb\n")
    review = tmp_path / "review.csv"
    write_review(propose(cats), review)
    result = apply(read_review(review), cats, packs)
    assert result["pieces_out"] == 3
    assert sorted(p.name for p in (packs / "outfit").iterdir()) == ["nova.csv", "nova.og.csv"]


# --- Apply phase: planner decisions and theme merges ----------------------------------------------

from organize_packs import apply_decisions, merge_themes  # noqa: E402


def test_apply_decisions_updates_rows_and_keeps_tags_when_empty():
    rows = [_row("a.csv", slot="", theme="abstract", variant="x", tags=["nsfw"]), _row("b.csv")]
    changed = apply_decisions(rows, [{"source": "a.csv", "slot": "markmaking", "theme": "abstract",
                                      "variant": "x", "tags": "", "action": "keep"}])
    assert (rows[0].slot, rows[0].tags, rows[0].action) == ("markmaking", ["nsfw"], "keep")
    assert [r.source for r in changed] == ["a.csv"]


def test_apply_decisions_sets_tags_and_skip():
    rows = [_row("a.csv", slot="")]
    apply_decisions(rows, [{"source": "a.csv", "slot": "", "theme": "generic", "variant": "",
                            "tags": "xcards, nsfw", "action": "skip"}])
    assert (rows[0].action, rows[0].tags) == ("skip", ["xcards", "nsfw"])


def test_apply_decisions_unknown_source_raises():
    with pytest.raises(SystemExit):
        apply_decisions([_row("a.csv")], [{"source": "nope.csv", "slot": "pose", "theme": "generic",
                                           "variant": "", "tags": "", "action": "keep"}])


def test_merge_themes_renames_theme_and_builds_variant():
    rows = [_row("a.csv", slot="bodytype", theme="ultra1"),
            _row("b.csv", slot="accessories", theme="space", variant="nsfw", tags=["nsfw"])]
    generated = merge_themes(rows, {"ultra1": "ultra", "space": "spacetime"})
    assert (rows[0].theme, rows[0].variant) == ("ultra", "ultra1")
    assert (rows[1].theme, rows[1].variant) == ("spacetime", "space-nsfw")
    assert [(g.source, g.note) for g in generated] == [("a.csv", ""), ("b.csv", "")]


def test_merge_themes_leaves_xcards_and_skip_rows_alone():
    rows = [_row("x.csv", slot="hair", theme="space", tags=["xcards"]),
            _row("s.csv", slot="pose", theme="space", action="skip")]
    assert merge_themes(rows, {"space": "spacetime"}) == []
    assert rows[0].theme == "space" and rows[1].theme == "space"


def test_merge_themes_resolves_clash_with_suffix_and_notes_it():
    rows = [_row("a.csv", slot="outfit", theme="spacetime", variant="space"),
            _row("b.csv", slot="outfit", theme="space")]
    generated = merge_themes(rows, {"space": "spacetime"})
    assert (rows[1].theme, rows[1].variant) == ("spacetime", "space-2")
    assert "clash" in generated[0].note and "a.csv" in generated[0].note


def test_decide_cli_updates_review_and_prints_generated_rows(tmp_path, capsys):
    from organize_packs import main
    review = tmp_path / "review.csv"
    write_review([_row("a.csv", slot="", theme="abstract", variant="x"),
                  _row("b.csv", slot="hair", theme="ultra1")], review)
    decisions = tmp_path / "decisions.csv"
    decisions.write_text("source,slot,theme,variant,tags,action\na.csv,markmaking,abstract,x,,keep\n",
                         encoding="utf-8")
    assert main(["decide", "--review", str(review), "--decisions", str(decisions),
                 "--merge", "ultra1=ultra"]) == 0
    rows = {r.source: r for r in read_review(review)}
    assert rows["a.csv"].slot == "markmaking"
    assert (rows["b.csv"].theme, rows["b.csv"].variant) == ("ultra", "ultra1")
    out = capsys.readouterr().out
    assert "b.csv,hair,ultra,ultra1,,keep" in out and "decisions applied: 1" in out


def test_apply_missing_source_is_a_validation_error_and_keeps_old_packs(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "cat_pose_generic.csv", "a\n")
    apply([_row("cat_pose_generic.csv")], cats, packs)
    with pytest.raises(SystemExit, match="gone.csv"):
        apply([_row("cat_pose_generic.csv"), _row("gone.csv", slot="hair")], cats, packs)
    assert (packs / "pose" / "generic.csv").is_file()


def test_apply_failure_midway_leaves_previous_packs_intact(tmp_path, monkeypatch):
    import organize_packs
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "cat_pose_generic.csv", "a\n")
    _write(cats / "cat_hair_generic.csv", "b\n")
    rows = [_row("cat_pose_generic.csv"), _row("cat_hair_generic.csv", slot="hair")]
    apply(rows, cats, packs)
    before = sorted(p.relative_to(packs).as_posix() for p in packs.rglob("*.csv"))
    real = organize_packs.parse_pack_text
    # written packs (they start with the header) read back empty, so every piece is "lost"
    monkeypatch.setattr(organize_packs, "parse_pack_text",
                        lambda text: ([], []) if text.startswith("prompt_piece") else real(text))
    with pytest.raises(SystemExit, match="piece lost"):
        apply(rows, cats, packs)
    monkeypatch.setattr(organize_packs, "parse_pack_text", real)
    assert sorted(p.relative_to(packs).as_posix() for p in packs.rglob("*.csv")) == before
    assert not list(tmp_path.glob("packs.*"))


# --- Ship phase: slot merges ----------------------------------------------------------------------

from organize_packs import merge_slots  # noqa: E402


def test_merge_slots_moves_rows_to_new_slot():
    rows = [_row("a.csv", slot="fx", theme="retroglitch"), _row("b.csv", slot="pose")]
    changes = merge_slots(rows, {"fx": "visualfx"})
    assert (rows[0].slot, rows[0].theme, rows[0].variant) == ("visualfx", "retroglitch", "")
    assert [(c.source, c.old_slot, c.note) for c in changes] == [("a.csv", "fx", "")]
    assert rows[1].slot == "pose"


def test_merge_slots_clash_appends_old_slot_and_notes_it():
    rows = [_row("s.csv", slot="setting", theme="nova", variant="og"),
            _row("c.csv", slot="scene", theme="nova", variant="og")]
    changes = merge_slots(rows, {"scene": "setting"})
    assert (rows[1].slot, rows[1].variant) == ("setting", "og-scene")
    assert "clash with s.csv" in changes[0].note


def test_merge_slots_leaves_skip_rows_alone():
    rows = [_row("k.csv", slot="fx", action="skip"), _row("a.csv", slot="fx", theme="x")]
    merge_slots(rows, {"fx": "visualfx"})
    assert rows[0].slot == "fx" and rows[1].slot == "visualfx"


def test_merge_slots_unknown_slot_is_a_clear_error():
    with pytest.raises(SystemExit, match="unknown slot 'nope'"):
        merge_slots([_row("a.csv", slot="fx")], {"nope": "visualfx"})


@pytest.mark.parametrize("flag", ["--merge-slot", "--merge"])
def test_decide_flag_without_equals_is_a_clear_error(tmp_path, capsys, flag):
    from organize_packs import main
    review = tmp_path / "review.csv"
    write_review([_row("a.csv", slot="fx")], review)
    with pytest.raises(SystemExit) as exc:
        main(["decide", "--review", str(review), flag, "fx"])
    assert exc.value.code == 2
    assert "OLD=NEW" in capsys.readouterr().err


def test_decide_cli_merge_slot_prints_rows(tmp_path, capsys):
    from organize_packs import main
    review = tmp_path / "review.csv"
    write_review([_row("a.csv", slot="fx", theme="retroglitch")], review)
    assert main(["decide", "--review", str(review), "--merge-slot", "fx=visualfx"]) == 0
    assert read_review(review)[0].slot == "visualfx"
    out = capsys.readouterr().out
    assert "slot-merge rows: 1" in out and "a.csv,visualfx,retroglitch,,,keep" in out


def test_apply_moving_a_pack_to_another_slot_needs_no_force(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "cat_fx_retro.csv", "trail\nglow\n")
    apply([_row("cat_fx_retro.csv", slot="fx", theme="retro")], cats, packs)
    apply([_row("cat_fx_retro.csv", slot="visualfx", theme="retro")], cats, packs)
    assert not (packs / "fx").exists()
    assert (packs / "visualfx" / "retro.csv").is_file()


def test_apply_still_refuses_a_stale_file_with_pieces_found_nowhere_else(tmp_path):
    cats, packs = tmp_path / "categories", tmp_path / "packs"
    _write(cats / "cat_fx_retro.csv", "trail\n")
    apply([_row("cat_fx_retro.csv", slot="fx", theme="retro")], cats, packs)
    _write(packs / "fx" / "retro.csv", "prompt_piece\ntrail\nhand-added piece\n")
    with pytest.raises(SystemExit, match="fx/retro.csv"):
        apply([_row("cat_fx_retro.csv", slot="visualfx", theme="retro")], cats, packs)
    assert (packs / "fx" / "retro.csv").is_file()
