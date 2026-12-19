"""One-time, reviewable cleanup of legacy prompt-piece CSVs into packs/<slot>/<theme>[.<variant>].csv.

    python modular_builder/tools/organize_packs.py propose   # writes tools/pack_review.csv
    (edit pack_review.csv in Excel: slot, theme, variant, tags, action)
    python modular_builder/tools/organize_packs.py decide --decisions d.csv --merge old=new --merge-slot old=new
                                                             # or apply planner decisions to it
    python modular_builder/tools/organize_packs.py apply     # writes packs/

categories/ is only ever read.
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILDER = HERE.parent
sys.path.insert(0, str(BUILDER))

from packlib import HEADER, parse_pack_text, read_text  # noqa: E402

SLOTS = {
    "quality", "base", "subject", "bodytype", "race", "age", "expression", "emotion", "eyes", "hair",
    "makeup", "hairmakeup", "skin", "outfit", "footwear", "accessories", "jewelry", "weapon", "pose",
    "action", "setting", "scene", "lighting", "camera", "lens", "palette", "mood", "vibe", "style",
    "artreference", "visualfx", "texture", "medium", "composition", "details",
    "atmosphere", "motif", "markmaking", "surface", "fx", "background",
}
TYPOS = {"jewlery": "jewelry", "hairakeup": "hairmakeup", "pallette": "palette", "outfit1": "outfit",
         "scene1": "scene", "clothing": "outfit", "colors": "palette", "outfits": "outfit",
         "settings": "setting", "specialdetails": "details"}
TAG_TOKENS = {"nsfw", "sfw", "pg13", "full"}
THEME_ALIASES = {"novaskyrift": "nova", "obsidian": "nova"}
LEADING_NOISE = {"cat", "x"}

XCARDS_ROOT = "xcards_aio_categories"
XCARDS_SLOTS = {
    "1Q_Quality": "quality", "2G_Girl/Age": "age", "2G_Girl/Anatomy": "bodytype", "2G_Girl/Body": "bodytype",
    "2G_Girl/Beauty": "details", "2G_Girl/Expressions": "expression", "2G_Girl/Eyes": "eyes",
    "2G_Girl/Hair": "hair", "2G_Girl/Makeup": "makeup", "2G_Girl/Race": "race", "2G_Girl/Skin": "skin",
    "3C_Clothing/Footwear": "footwear", "3C_Clothing": "outfit", "4P_Pose": "pose", "5L_Locations": "setting",
    "6E_AltCulture": "style", "8F_Cosplay_Furry": "outfit", "7R_Randomizer": "action",
    "9B_BDSM/Loc": "setting", "9B_BDSM/Outfit": "outfit",
}
NSFW_XCARDS = ("2G_Girl/Anatomy", "3C_Clothing/Main/Panties", "3C_Clothing/Main/Sexy", "9B_BDSM")
VARIANT_MAX = 40

COLUMNS = ["source", "pieces", "slot", "theme", "variant", "tags", "action", "duplicate_of", "note"]
ACTIONS = {"keep", "skip", "merge"}


@dataclass
class ReviewRow:
    source: str
    pieces: int
    slot: str
    theme: str
    variant: str
    tags: list[str] = field(default_factory=list)
    action: str = "keep"
    duplicate_of: str = ""
    note: str = ""


def _clean(token: str) -> str:
    return re.sub(r"[^a-z0-9-]", "", token.lower().replace("_", "-").replace(" ", "-")).strip("-")


def _dash_join(parts: list[str], limit: int | None = None) -> str:
    joined = re.sub(r"-{2,}", "-", "-".join(p for p in (_clean(x) for x in parts) if p))
    if limit is not None:
        joined = joined[:limit]
    return joined.strip("-")


def _guess_xcards(rel: str) -> tuple[str, str, str, list[str], str]:
    inner = rel[len(XCARDS_ROOT) + 1:]
    inner_noext = inner[:-4] if inner.lower().endswith(".csv") else inner
    folder = inner_noext.rsplit("/", 1)[0] if "/" in inner_noext else ""
    slot, rest = "", inner_noext
    for prefix in sorted(XCARDS_SLOTS, key=len, reverse=True):
        if folder == prefix or folder.startswith(prefix + "/"):
            slot, rest = XCARDS_SLOTS[prefix], inner_noext[len(prefix) + 1:]
            break
    tags = ["xcards"]
    if any(inner.startswith(p + "/") or inner == p for p in NSFW_XCARDS):
        tags.append("nsfw")
    # The converted stems repeat their folders ("Piercing/placement/cat_piercing_placement_nipple"):
    # keep only the stem words the folders don't already say.
    rest_folders, stem = (rest.rsplit("/", 1) if "/" in rest else ("", rest))
    folder_words = {w for part in folder.split("/") for w in re.split(r"[_\s]+", part.lower()) if w}
    stem_tokens = [t for t in re.split(r"[_\s]+", stem.lower()) if t and t != "cat"]
    if not slot:  # unmapped section: a slot word in the file name is a good guess
        slot = next((TYPOS.get(t, t) for t in stem_tokens if TYPOS.get(t, t) in SLOTS), "")
    stem_tokens = [t for t in stem_tokens if t not in folder_words] or stem_tokens
    parts = (rest_folders.split("/") if rest_folders else []) + stem_tokens
    variant = _dash_join(parts, VARIANT_MAX)
    return slot, "xcards", variant, tags, "" if slot else "needs slot"


def guess_slot_theme(rel_path: str) -> tuple[str, str, str, list[str], str]:
    """(slot, theme, variant, tags, note) for a legacy CSV path relative to categories/."""
    rel = rel_path.replace("\\", "/")
    if rel.startswith(XCARDS_ROOT + "/"):
        return _guess_xcards(rel)
    stem = rel.rsplit("/", 1)[-1]
    if stem.lower().endswith(".csv"):
        stem = stem[:-4]
    tokens = [t for t in re.split(r"[_\s]+", stem.lower().strip()) if t]
    while tokens and tokens[0] in LEADING_NOISE:
        tokens.pop(0)
    tokens = [TYPOS.get(t, t) for t in tokens]

    tags = [t for t in tokens if t in TAG_TOKENS]
    tokens = [t for t in tokens if t not in TAG_TOKENS]

    slot, slot_span = "", (0, 0)
    for i in range(len(tokens)):
        pair = tokens[i] + tokens[i + 1] if i + 1 < len(tokens) else None
        if pair and pair in SLOTS:
            slot, slot_span = pair, (i, i + 2)
            break
        if tokens[i] in SLOTS:
            slot, slot_span = tokens[i], (i, i + 1)
            break
    rest = tokens[:slot_span[0]] + tokens[slot_span[1]:] if slot else tokens
    rest = [r for r in (_clean(t) for t in rest) if r]
    theme = THEME_ALIASES.get(rest[0], rest[0]) if rest else "generic"
    variant = _dash_join(rest[1:])
    return slot, theme, variant, tags, "" if slot else "needs slot"


def _iter_csvs(categories_dir: Path):
    for f in sorted(categories_dir.rglob("*")):
        if f.is_file() and f.suffix.lower() == ".csv":
            yield f.relative_to(categories_dir).as_posix(), f


def load_pieces(path: Path) -> list[str]:
    return parse_pack_text(read_text(path))[0]


def _has_header(text: str) -> bool:
    for line in text.lstrip("﻿").splitlines():
        if line.strip():
            return line.strip().lower() == HEADER
    return True


def _unique_variant(slot: str, theme: str, variant: str, tags: list[str], taken) -> str:
    """Clash rule: try the tag words as the variant first, then -2, -3, ..."""
    by_tag = _dash_join([variant] + tags) if tags else ""
    if by_tag and (slot, theme, by_tag) not in taken:
        return by_tag
    n = 2
    while (slot, theme, f"{variant}-{n}" if variant else str(n)) in taken:
        n += 1
    return f"{variant}-{n}" if variant else str(n)


def propose(categories_dir: Path) -> list[ReviewRow]:
    categories_dir = Path(categories_dir)
    rows: list[ReviewRow] = []
    seen_content: dict[tuple, str] = {}
    targets: dict[tuple, str] = {}
    for rel, path in sorted(_iter_csvs(categories_dir), key=lambda x: x[0]):
        pieces = load_pieces(path)
        slot, theme, variant, tags, note = guess_slot_theme(rel)
        row = ReviewRow(rel, len(pieces), slot, theme, variant, tags, "keep", "", note)
        key = tuple(pieces)
        if not pieces:
            row.action, row.note = "skip", "empty file"
        elif key in seen_content:
            row.action, row.duplicate_of = "skip", seen_content[key]
        else:
            seen_content[key] = rel
            if slot:
                target = (slot, theme, variant)
                if target in targets:
                    row.variant = _unique_variant(slot, theme, variant, tags, targets)
                    row.note = f"renamed: collides with {targets[target]}; set action=merge to combine"
                    target = (slot, theme, row.variant)
                targets[target] = rel
        rows.append(row)
    return rows


def write_review(rows: list[ReviewRow], path: Path) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([r.source, r.pieces, r.slot, r.theme, r.variant, ", ".join(r.tags), r.action,
                    r.duplicate_of, r.note])
    Path(path).write_text(buf.getvalue(), encoding="utf-8-sig", newline="")


def summarize(rows: list[ReviewRow], categories_dir: Path) -> str:
    recovered = sum(
        1 for r in rows
        if r.pieces and not _has_header(read_text(Path(categories_dir) / r.source))
    )
    dups = sum(1 for r in rows if r.duplicate_of)
    empty = sum(1 for r in rows if r.note == "empty file")
    needs = [r.source for r in rows if r.action != "skip" and not r.slot]
    lines = [
        f"files:                 {len(rows)}",
        f"pieces:                {sum(r.pieces for r in rows)}",
        f"duplicate files skip:  {dups}",
        f"empty files skip:      {empty}",
        f"first pieces recovered:{recovered:>3} files had no prompt_piece header",
        f"needs slot:            {len(needs)}",
    ]
    lines += [f"  - {s}" for s in needs]
    return "\n".join(lines)


NAME_RE = re.compile(r"^[a-z0-9-]+$")
VARIANT_RE = re.compile(r"^[a-z0-9-]*$")


def read_review(path: Path) -> list[ReviewRow]:
    data = Path(path).read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    rows = []
    for rec in csv.DictReader(io.StringIO(text)):
        rec = {k.strip(): (v or "").strip() for k, v in rec.items() if k}
        try:
            pieces = int(rec.get("pieces") or 0)
        except ValueError:
            pieces = 0
        rows.append(ReviewRow(
            source=rec.get("source", ""), pieces=pieces, slot=rec.get("slot", ""),
            theme=rec.get("theme", ""), variant=rec.get("variant", ""),
            tags=[t.strip().lower() for t in rec.get("tags", "").split(",") if t.strip()],
            action=rec.get("action", "").lower(), duplicate_of=rec.get("duplicate_of", ""),
            note=rec.get("note", ""),
        ))
    return rows


def _target(r: ReviewRow) -> tuple[str, str, str]:
    return (r.slot, r.theme, r.variant)


def validate(rows: list[ReviewRow]) -> list[str]:
    errors: list[str] = []
    keeps: dict[tuple, str] = {}
    for r in rows:
        if r.action not in ACTIONS:
            errors.append(f"{r.source}: unknown action '{r.action}' (use keep, skip or merge)")
            continue
        if r.action == "skip":
            continue
        if not NAME_RE.match(r.slot):
            errors.append(f"{r.source}: slot '{r.slot}' missing or invalid (lower-case letters, digits, -)")
        if not NAME_RE.match(r.theme):
            errors.append(f"{r.source}: theme '{r.theme}' missing or invalid (lower-case letters, digits, -)")
        if not VARIANT_RE.match(r.variant):
            errors.append(f"{r.source}: variant '{r.variant}' invalid (lower-case letters, digits, -)")
        if r.action == "keep":
            if _target(r) in keeps:
                errors.append(f"{r.source}: same slot/theme/variant as {keeps[_target(r)]} "
                              "(change one, or set action=merge)")
            else:
                keeps[_target(r)] = r.source
    for r in rows:
        if r.action == "merge" and _target(r) not in keeps:
            errors.append(f"{r.source}: action=merge but no keep row has slot/theme/variant {_target(r)}")
    return errors


@dataclass
class MergeChange:
    source: str
    old_theme: str
    old_variant: str
    row: ReviewRow
    note: str = ""
    old_slot: str = ""


def apply_decisions(rows: list[ReviewRow], decisions: list[dict]) -> list[ReviewRow]:
    """Set slot/theme/variant/action (and tags, when given) on the rows the planner decided."""
    by_source = {r.source: r for r in rows}
    changed = []
    for d in decisions:
        d = {k.strip(): (v or "").strip() for k, v in d.items() if k}
        row = by_source.get(d.get("source", ""))
        if row is None:
            raise SystemExit(f"decision for unknown source: {d.get('source')!r}")
        row.slot, row.theme, row.variant = d.get("slot", ""), d.get("theme", ""), d.get("variant", "")
        row.action = d.get("action", "").lower()
        if d.get("tags"):
            row.tags = [t.strip().lower() for t in d["tags"].split(",") if t.strip()]
        changed.append(row)
    return changed


def merge_themes(rows: list[ReviewRow], mapping: dict[str, str]) -> list[MergeChange]:
    """Fold old themes into new ones: new variant = old theme [+ '-' + old variant].

    xcards rows and skip rows are left alone. A clash with an existing keep row uses the
    same clash rule as propose (tag words, then -2, -3) and is noted on the change.
    """
    def eligible(r):
        return (r.action in ("keep", "merge") and r.theme in mapping
                and r.theme != "xcards" and "xcards" not in r.tags)

    taken = {_target(r): r.source for r in rows if r.action == "keep" and not eligible(r)}
    moved: dict[tuple, tuple] = {}
    changes = []
    for r in rows:
        if not eligible(r) or r.action != "keep":
            continue
        old = _target(r)
        theme, variant = mapping[r.theme], _dash_join([r.theme, r.variant])
        change = MergeChange(r.source, r.theme, r.variant, r)
        if (r.slot, theme, variant) in taken:
            change.note = f"clash with {taken[(r.slot, theme, variant)]}"
            variant = _unique_variant(r.slot, theme, variant, r.tags, taken)
            change.note += f"; renamed to {theme}.{variant}"
        r.theme, r.variant = theme, variant
        taken[_target(r)] = r.source
        moved[old] = _target(r)
        changes.append(change)
    for r in rows:
        if eligible(r) and r.action == "merge":
            change = MergeChange(r.source, r.theme, r.variant, r)
            new = moved.get(_target(r), (r.slot, mapping[r.theme], _dash_join([r.theme, r.variant])))
            r.theme, r.variant = new[1], new[2]
            changes.append(change)
    return changes


def merge_slots(rows: list[ReviewRow], mapping: dict[str, str]) -> list[MergeChange]:
    """Move every keep/merge row of slot OLD to slot NEW (theme and variant unchanged).

    On a clash with an existing keep row the old slot name is added to the variant
    (setting/nova.og-scene); if that is taken too, the -2, -3 rule applies. Skip rows stay.
    """
    live = {r.slot for r in rows if r.action in ("keep", "merge")}
    for old in mapping:
        if old not in live:
            raise SystemExit(f"unknown slot '{old}': no keep/merge row uses it")
    taken = {_target(r): r.source for r in rows if r.action == "keep" and r.slot not in mapping}
    moved: dict[tuple, tuple] = {}
    changes = []
    for r in rows:
        if r.action != "keep" or r.slot not in mapping:
            continue
        old_target, new_slot = _target(r), mapping[r.slot]
        change = MergeChange(r.source, r.theme, r.variant, r, old_slot=r.slot)
        variant = r.variant
        if (new_slot, r.theme, variant) in taken:
            change.note = f"clash with {taken[(new_slot, r.theme, variant)]}"
            variant = _dash_join([variant, r.slot])
            if (new_slot, r.theme, variant) in taken:
                variant = _unique_variant(new_slot, r.theme, variant, [], taken)
            change.note += f"; renamed to {new_slot}/{r.theme}.{variant}"
        r.slot, r.variant = new_slot, variant
        taken[_target(r)] = r.source
        moved[old_target] = _target(r)
        changes.append(change)
    for r in rows:
        if r.action == "merge" and r.slot in mapping:
            change = MergeChange(r.source, r.theme, r.variant, r, old_slot=r.slot)
            r.slot, r.theme, r.variant = moved.get(_target(r), (mapping[r.slot], r.theme, r.variant))
            changes.append(change)
    return changes


def _old_new(value: str) -> tuple[str, str]:
    old, sep, new = value.partition("=")
    if not sep or not old.strip() or not new.strip():
        raise argparse.ArgumentTypeError(f"expected OLD=NEW, got {value!r}")
    return old.strip(), new.strip()


def _pack_filename(slot: str, theme: str, variant: str) -> Path:
    return Path(slot) / (f"{theme}.{variant}.csv" if variant else f"{theme}.csv")


def apply(rows: list[ReviewRow], categories_dir: Path, packs_dir: Path, force: bool = False) -> dict:
    categories_dir, packs_dir = Path(categories_dir), Path(packs_dir)
    errors = validate(rows)
    errors += [f"{r.source}: source file not found in {categories_dir}" for r in rows
               if r.action in ("keep", "merge") and not (categories_dir / r.source).is_file()]
    if errors:
        raise SystemExit("Review table has problems:\n  " + "\n  ".join(errors))

    groups: dict[tuple, list[ReviewRow]] = {}
    for r in rows:
        if r.action == "keep":
            groups.setdefault(_target(r), []).insert(0, r)
        elif r.action == "merge":
            groups.setdefault(_target(r), []).append(r)
    targets = {_pack_filename(*t) for t in groups}

    # Build next to packs/ and swap in at the end, so a failure leaves the old packs/ untouched.
    final_dir = packs_dir
    packs_dir = final_dir.with_name(final_dir.name + ".building")
    if packs_dir.exists():
        shutil.rmtree(packs_dir)
    packs_dir.mkdir(parents=True)
    try:
        result = _write_packs(groups, categories_dir, packs_dir)
        if final_dir.exists() and not force:
            foreign = _files_that_would_lose_pieces(final_dir, packs_dir, targets)
            if foreign:
                raise SystemExit("packs/ holds files this review would delete, with pieces found nowhere in "
                                 "the new packs (re-run with --force to delete them):\n  " + "\n  ".join(foreign))
    except BaseException:
        shutil.rmtree(packs_dir, ignore_errors=True)
        raise
    if final_dir.exists():
        shutil.rmtree(final_dir)
    os.replace(packs_dir, final_dir)
    return result


def _files_that_would_lose_pieces(old_dir: Path, new_dir: Path, targets: set) -> list[str]:
    """Files in old_dir the new build drops whose pieces don't all reappear somewhere in new_dir.

    A pack apply wrote earlier and the table has since moved (another slot, theme or variant) loses
    nothing and may go; a hand-added file, or one with hand-added pieces, is protected.
    """
    kept: set[str] = set()
    for f in new_dir.rglob("*.csv"):
        kept.update(parse_pack_text(read_text(f))[0])
    out = []
    for f in sorted(old_dir.rglob("*")):
        if not f.is_file() or f.relative_to(old_dir) in targets:
            continue
        pieces = parse_pack_text(read_text(f))[0] if f.suffix.lower() == ".csv" else ["<not a pack>"]
        if not pieces or any(piece not in kept for piece in pieces):
            out.append(f.relative_to(old_dir).as_posix())
    return out


def _write_packs(groups: dict, categories_dir: Path, packs_dir: Path) -> dict:
    pieces_in = pieces_out = 0
    for target, members in groups.items():
        pieces: list[str] = []
        tags: list[str] = []
        sources: dict[str, list[str]] = {}
        for r in members:
            src = load_pieces(categories_dir / r.source)
            sources[r.source] = src
            pieces_in += len(src)
            pieces.extend(src)
            tags.extend(t for t in r.tags if t not in tags)
        unique = list(dict.fromkeys(pieces))
        lines = [HEADER] + ([f"# tags: {', '.join(tags)}"] if tags else []) + unique
        out = packs_dir / _pack_filename(*target)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))

        written = set(parse_pack_text(read_text(out))[0])
        for source, src in sources.items():
            missing = [p for p in src if p not in written]
            if missing:
                raise SystemExit(f"{source}: piece lost writing {out}: {missing[0]!r}")
        pieces_out += len(unique)
    return {"packs_written": len(groups), "pieces_in": pieces_in, "pieces_out": pieces_out}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose")
    p.add_argument("--categories", type=Path, default=BUILDER / "categories")
    p.add_argument("--review", type=Path, default=HERE / "pack_review.csv")
    a = sub.add_parser("apply")
    a.add_argument("--review", type=Path, default=HERE / "pack_review.csv")
    a.add_argument("--categories", type=Path, default=BUILDER / "categories")
    a.add_argument("--packs", type=Path, default=BUILDER / "packs")
    a.add_argument("--force", action="store_true")
    d = sub.add_parser("decide", help="apply planner decisions and theme merges to the review table")
    d.add_argument("--review", type=Path, default=HERE / "pack_review.csv")
    d.add_argument("--decisions", type=Path, help="CSV: source,slot,theme,variant,tags,action")
    d.add_argument("--merge", action="append", default=[], metavar="OLD=NEW", type=_old_new,
                   help="fold theme OLD into NEW (repeatable)")
    d.add_argument("--merge-slot", action="append", default=[], metavar="OLD=NEW", type=_old_new,
                   help="move every pack of slot OLD into slot NEW (repeatable)")
    args = ap.parse_args(argv)

    if args.cmd == "decide":
        rows = read_review(args.review)
        decided = []
        if args.decisions:
            with open(args.decisions, encoding="utf-8-sig", newline="") as fh:
                decided = apply_decisions(rows, list(csv.DictReader(fh)))
        changes = merge_themes(rows, dict(args.merge))
        try:
            slot_changes = merge_slots(rows, dict(args.merge_slot)) if args.merge_slot else []
        except SystemExit as exc:
            print(exc, file=sys.stderr)
            return 1
        write_review(rows, args.review)
        print(f"decisions applied: {len(decided)}\ntheme-merge rows: {len(changes)}\n"
              f"slot-merge rows: {len(slot_changes)}")
        changes += slot_changes
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(["source", "slot", "theme", "variant", "tags", "action", "old_theme", "old_variant", "note",
                      "old_slot"])
        for c in changes:
            r = c.row
            out.writerow([r.source, r.slot, r.theme, r.variant, ", ".join(r.tags), r.action,
                          c.old_theme, c.old_variant, c.note, c.old_slot])
        return 0

    if args.cmd == "propose":
        rows = propose(args.categories)
        write_review(rows, args.review)
        print(summarize(rows, args.categories))
        print(f"\nReview table: {args.review}")
        return 0
    try:
        result = apply(read_review(args.review), args.categories, args.packs, force=args.force)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"packs written: {result['packs_written']}\n"
          f"pieces in:     {result['pieces_in']} (from kept/merged files)\n"
          f"pieces out:    {result['pieces_out']} (exact repeats inside a pack removed)\n"
          f"into:          {args.packs}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
