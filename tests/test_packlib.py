import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "modular_builder"))

from packlib import list_packs, parse_pack_text, split_pack_name  # noqa: E402


def test_header_skipped_only_when_prompt_piece():
    assert parse_pack_text("prompt_piece\na\nb\n") == (["a", "b"], [])
    assert parse_pack_text("a\nb\n") == (["a", "b"], [])


def test_tags_and_comments():
    pieces, tags = parse_pack_text("prompt_piece\n# tags: NSFW, closeup \n# note\n\nx\n")
    assert pieces == ["x"]
    assert tags == ["nsfw", "closeup"]


def test_parse_crlf_bom_and_quoted_commas():
    text = '﻿prompt_piece\r\n"coat, with trim"\r\n  plain  \r\n'
    assert parse_pack_text(text) == (["coat, with trim", "plain"], [])


def test_doubled_quotes_inside_quoted_piece():
    assert parse_pack_text('"a ""neon"" sign"\n') == (['a "neon" sign'], [])


def test_split_pack_name():
    assert split_pack_name("nova.og.csv") == ("nova", "og")
    assert split_pack_name("vintage-70s.csv") == ("vintage-70s", "")
    assert split_pack_name("xcards.hair-colors.csv") == ("xcards", "hair-colors")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_list_packs(tmp_path):
    packs_dir = tmp_path / "packs"
    _write(packs_dir / "outfit" / "nova.csv", "prompt_piece\n# tags: nsfw\nred coat\nblue coat\n")
    _write(packs_dir / "outfit" / "nova.og.csv", "prompt_piece\ngreen coat\n")
    _write(packs_dir / "stray.csv", "x\n")
    _write(packs_dir / "a" / "b" / "deep.csv", "y\n")

    packs = list_packs(packs_dir)

    assert [(p["slot"], p["theme"], p["variant"]) for p in packs] == [
        ("outfit", "nova", ""),
        ("outfit", "nova", "og"),
    ]
    assert packs[0]["path"] == "packs/outfit/nova.csv"
    assert packs[0]["count"] == 2
    assert packs[0]["tags"] == ["nsfw"]
    assert packs[0]["pieces"] == ["red coat", "blue coat"]


def test_list_packs_missing_dir(tmp_path):
    assert list_packs(tmp_path / "packs") == []


def test_list_packs_reads_cp1252(tmp_path):
    p = tmp_path / "packs" / "hair" / "generic.csv"
    p.parent.mkdir(parents=True)
    p.write_bytes("caf\xe9 curls\n".encode("cp1252"))
    assert list_packs(tmp_path / "packs")[0]["pieces"] == ["café curls"]
