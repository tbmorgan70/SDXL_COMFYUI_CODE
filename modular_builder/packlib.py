"""Read prompt-piece packs: packs/<slot>/<theme>[.<variant>].csv.

Pack file rules (spec 2026-12-13):
- optional header line ``prompt_piece`` (ignored);
- optional ``# tags: a, b`` line; any other line starting with ``#`` is a comment;
- blank lines ignored; outer double quotes stripped; pieces trimmed.
"""
from __future__ import annotations

from pathlib import Path

HEADER = "prompt_piece"


def _unquote(line: str) -> str:
    if len(line) >= 2 and line.startswith('"') and line.endswith('"'):
        return line[1:-1].replace('""', '"')
    return line


def parse_pack_text(text: str) -> tuple[list[str], list[str]]:
    """Return (pieces, tags) from a pack file's text."""
    pieces: list[str] = []
    tags: list[str] = []
    seen_content = False
    for raw in text.lstrip("﻿").splitlines():
        line = raw.strip()
        if not line:
            continue
        if not seen_content and line.lower() == HEADER:
            seen_content = True
            continue
        seen_content = True
        if line.startswith("#"):
            body = line[1:].strip()
            if body.lower().startswith("tags:"):
                tags.extend(t.strip().lower() for t in body[5:].split(",") if t.strip())
            continue
        piece = _unquote(line).strip()
        if piece:
            pieces.append(piece)
    return pieces, tags


def read_text(path: Path) -> str:
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def split_pack_name(filename: str) -> tuple[str, str]:
    """'nova.og.csv' -> ('nova', 'og'); 'nova.csv' -> ('nova', '')."""
    stem = filename[:-4] if filename.lower().endswith(".csv") else filename
    theme, _, variant = stem.partition(".")
    return theme, variant


def list_packs(packs_dir: Path) -> list[dict]:
    """Every packs/<slot>/*.csv as a dict, sorted by (slot, theme, variant)."""
    packs_dir = Path(packs_dir)
    if not packs_dir.is_dir():
        return []
    out: list[dict] = []
    for slot_dir in packs_dir.iterdir():
        if not slot_dir.is_dir():
            continue
        for f in slot_dir.iterdir():
            if not (f.is_file() and f.suffix.lower() == ".csv"):
                continue
            pieces, tags = parse_pack_text(read_text(f))
            theme, variant = split_pack_name(f.name)
            out.append({
                "slot": slot_dir.name,
                "theme": theme,
                "variant": variant,
                "tags": tags,
                "path": f"{packs_dir.name}/{slot_dir.name}/{f.name}",
                "count": len(pieces),
                "pieces": pieces,
            })
    out.sort(key=lambda p: (p["slot"], p["theme"], p["variant"]))
    return out
