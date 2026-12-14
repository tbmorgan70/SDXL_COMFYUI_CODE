# Modular Builder v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clean the prompt-piece collection into `packs/<slot>/<theme>[.<variant>].csv` through a reviewable script, and ship a new standalone page (`modular_builder_v2.html`) with per-recipe slot order, theme/tag filtering and save-batch-to-path.

**Architecture:** Python stdlib only. `packlib.py` reads the pack format; `tools/organize_packs.py` proposes and applies the one-time cleanup; `builder_server.py` serves files plus a small JSON API (packs, save-batch, recipes) bound to 127.0.0.1 and is started by `start_server.py`. The page's logic (filtering, pooling, no-repeat draws, prompt join, batches) lives in `builder_core.js` (plain functions, tested with `node --test`); `modular_builder_v2.html` is the UI on top.

**Tech Stack:** Python 3.11.9 stdlib (`http.server`, `csv`, `json`, `dataclasses`), pytest, vanilla HTML/CSS/JS (no libraries, no CDN), Node 24 for JS unit tests only.

**Spec:** `docs/superpowers/specs/2026-12-13-modular-builder-v2-design.md`

## Global Constraints

- Run Python as `python` (3.11.9). Never `py -3` (resolves to 3.13 without deps).
- No new dependencies: Python stdlib only; page uses no external libraries or CDN (works offline).
- Do not modify `modular_builder/categories/` or `modular_builder/modular_prompt_builder.html` (legacy page must keep working).
- Pack layout: `modular_builder/packs/<slot>/<theme>.csv` or `<theme>.<variant>.csv`; all parts lower-case, words joined with `-`; theme = part before the first `.`.
- Pack file: optional header line `prompt_piece`; optional `# tags: a, b` line before the first piece; other `#` lines are comments; blank lines ignored; outer double quotes stripped; pieces trimmed.
- Themes `generic` and `base` are always shown regardless of the theme filter.
- ★ pool draw: pick a pack uniformly, then a piece from it; no repeats within a pack until it is exhausted.
- Server binds `127.0.0.1` only; save-batch path must be absolute, end in `.txt`, and its folder must exist.
- Recipes are files in `modular_builder/recipes/<name>.json`; names match `^[A-Za-z0-9 _-]{1,64}$` (plus the reserved `_last`).
- Versions: Modular Builder → **v3.0.0**; repository version **3.11.0 → 3.12.0** in `VERSION.md`.
- Tests: `python -m pytest` from the repo root (`pytest.ini` → `tests/`). Checked-out files are CRLF: use the Edit tool for multi-line edits, not heredoc patch scripts.

## Review Focus

1. **CRLF, UTF-8 BOM and quoted commas in existing CSVs** — pieces must come through without `\r`, without a BOM glued to the first piece, and with commas inside quotes kept (Task 1 test `test_parse_crlf_bom_and_quoted_commas`).
2. **Review table re-saved by Excel as cp1252 "CSV (Comma delimited)"** — `--apply` must still read it, not crash on decode (Task 3 test `test_read_review_cp1252`).
3. **Save path with spaces/non-ASCII, and append to a file with no trailing newline** — the new batch must start on its own line (Task 4 tests `test_save_batch_append_no_trailing_newline`, `test_save_batch_path_with_spaces`).
4. **A recipe pointing at a pack that no longer exists** (renamed after re-running cleanup) — the row shows "missing pack", the prompt and batch skip it, nothing throws (Task 5 test `poolFor returns [] for a missing pack`; Task 6 checklist item).
5. **A slot whose pool is empty** (filter hides everything, or empty pack) — draw returns `""`, never loops forever; batch still produces `count` lines (Task 5 test `draw from empty pool returns empty string`).

---

### Task 1: Pack format library

**Files:**
- Create: `modular_builder/packlib.py`
- Test: `tests/test_packlib.py`

**Interfaces:**
- Produces:
  - `parse_pack_text(text: str) -> tuple[list[str], list[str]]` — returns `(pieces, tags)`.
  - `split_pack_name(filename: str) -> tuple[str, str]` — `"nova.og.csv" -> ("nova", "og")`, `"nova.csv" -> ("nova", "")`.
  - `list_packs(packs_dir: Path) -> list[dict]` — one dict per `packs/<slot>/*.csv`: `{"slot", "theme", "variant", "tags", "path", "count", "pieces"}`; `path` is POSIX, relative to `packs_dir.parent` (e.g. `"packs/outfit/nova.og.csv"`); sorted by `(slot, theme, variant)`; files directly in `packs/` or nested deeper than one folder are ignored.
- Tests import with `sys.path.insert(0, str(REPO / "modular_builder"))` (same pattern as `tests/test_dataset_builder.py`).

- [ ] **Step 1: Write the failing tests**

```python
def test_header_skipped_only_when_prompt_piece():
    assert parse_pack_text("prompt_piece\na\nb\n") == (["a", "b"], [])
    assert parse_pack_text("a\nb\n") == (["a", "b"], [])      # first piece kept

def test_tags_and_comments():
    pieces, tags = parse_pack_text("prompt_piece\n# tags: NSFW, closeup \n# note\n\nx\n")
    assert pieces == ["x"] and tags == ["nsfw", "closeup"]

def test_parse_crlf_bom_and_quoted_commas():
    text = '\ufeffprompt_piece\r\n"coat, with trim"\r\n  plain  \r\n'
    assert parse_pack_text(text) == (["coat, with trim", "plain"], [])

def test_split_pack_name():
    assert split_pack_name("nova.og.csv") == ("nova", "og")
    assert split_pack_name("vintage-70s.csv") == ("vintage-70s", "")
    assert split_pack_name("xcards.hair-colors.csv") == ("xcards", "hair-colors")

def test_list_packs(tmp_path):
    # packs/outfit/nova.csv (2 pieces, tags nsfw), packs/outfit/nova.og.csv, packs/stray.csv, packs/a/b/deep.csv
    ...
    packs = list_packs(tmp_path / "packs")
    assert [(p["slot"], p["theme"], p["variant"]) for p in packs] == [("outfit", "nova", ""), ("outfit", "nova", "og")]
    assert packs[0]["path"] == "packs/outfit/nova.csv" and packs[0]["count"] == 2 and packs[0]["tags"] == ["nsfw"]
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_packlib.py -v`
Expected: FAIL (`ModuleNotFoundError: packlib`)

- [ ] **Step 3: Implement `packlib.py`**

Strip a leading BOM, split with `splitlines()`. Header = first non-blank line equal to `prompt_piece` (case-insensitive). Strip outer double quotes only when the line both starts and ends with `"` (and undo `""` → `"` inside). Read files as `utf-8-sig`, falling back to `cp1252`.

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest tests/test_packlib.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modular_builder/packlib.py tests/test_packlib.py
git commit -m "Modular Builder: pack format reader (packlib)"
```

---

### Task 2: Cleanup — propose

**Files:**
- Create: `modular_builder/tools/organize_packs.py`
- Test: `tests/test_organize_packs.py`

**Interfaces:**
- Consumes: none from Task 1 except the pack-format rules (legacy CSVs are read with Task 1's `parse_pack_text`, which already keeps a header-less first line).
- Produces:
  - `@dataclass ReviewRow: source: str; pieces: int; slot: str; theme: str; variant: str; tags: list[str]; action: str; duplicate_of: str; note: str` — `source` is POSIX path relative to `categories/`; `action` ∈ `{"keep", "skip", "merge"}`.
  - `guess_slot_theme(rel_path: str) -> tuple[str, str, str, list[str], str]` → `(slot, theme, variant, tags, note)`.
  - `propose(categories_dir: Path) -> list[ReviewRow]`
  - `write_review(rows: list[ReviewRow], path: Path) -> None` — UTF-8 **with BOM**; columns `source, pieces, slot, theme, variant, tags, action, duplicate_of, note`; tags joined with `, `.
  - CLI: `python modular_builder/tools/organize_packs.py propose [--categories DIR] [--review FILE]` (defaults: `modular_builder/categories`, `modular_builder/tools/pack_review.csv`); prints totals: files, pieces, duplicate files skipped, first pieces recovered, rows needing a slot.

**Naming rules (values from the spec, decided here):**
- `SLOTS` = spec vocabulary `quality, base, subject, bodytype, race, age, expression, emotion, eyes, hair, makeup, hairmakeup, skin, outfit, footwear, accessories, jewelry, weapon, pose, action, setting, scene, lighting, camera, lens, palette, mood, vibe, style, artreference, visualfx, texture, medium, composition, details` plus `atmosphere, motif, markmaking, surface, fx, background`.
- `TYPOS = {"jewlery": "jewelry", "hairakeup": "hairmakeup", "pallette": "palette", "outfit1": "outfit", "scene1": "scene", "clothing": "outfit"}`.
- `TAG_TOKENS = {"nsfw", "sfw", "pg13", "full"}` — removed from the name, added to tags.
- `THEME_ALIASES = {"novaskyrift": "nova", "obsidian": "nova"}`; `vintage_*` keeps theme `vintage` with the rest as variant.
- Tokenize the filename stem: lower-case, strip, split on `_` and spaces, drop empties and leading `cat`/`x`, apply `TYPOS`. Slot = first token (or adjacent two-token join, checked first, e.g. `hair`+`makeup` → `hairmakeup`) found in `SLOTS`. Remaining non-tag tokens: first → theme (after alias), rest → variant joined by `-`. No theme tokens → theme `generic`. No slot → slot `""`, note `needs slot`.
- xcards (`xcards_aio_categories/<Section>/…/<file>.csv`): theme `xcards`; variant = the folders below the matched `XCARDS_SLOTS` prefix plus the file stem, lower-case, `-`-joined, max 40 chars (`2G_Girl/Hair/Colors/blonde.csv` → `colors-blonde`; unmatched → everything below `xcards_aio_categories/`); tags `["xcards"]` + `"nsfw"` when the path starts with any of `NSFW_XCARDS = ("2G_Girl/Anatomy", "3C_Clothing/Main/Panties", "3C_Clothing/Main/Sexy", "9B_BDSM")`. Slot from longest-prefix match in:
  `XCARDS_SLOTS = {"1Q_Quality": "quality", "2G_Girl/Age": "age", "2G_Girl/Anatomy": "bodytype", "2G_Girl/Body": "bodytype", "2G_Girl/Beauty": "details", "2G_Girl/Expressions": "expression", "2G_Girl/Eyes": "eyes", "2G_Girl/Hair": "hair", "2G_Girl/Makeup": "makeup", "2G_Girl/Race": "race", "2G_Girl/Skin": "skin", "3C_Clothing/Footwear": "footwear", "3C_Clothing": "outfit", "4P_Pose": "pose", "5L_Locations": "setting", "6E_AltCulture": "style", "8F_Cosplay_Furry": "outfit"}`; unmatched → `needs slot`.
- Duplicates: files whose normalised piece list (trimmed, in order) is identical → first by sorted `source` is `keep`, others `skip` with `duplicate_of`.
- Collisions: two `keep` rows with the same `(slot, theme, variant)` → later one's variant gets `-2`, `-3`… (or becomes `2` when empty); note `renamed: collides with <source>; set action=merge to combine`.

- [ ] **Step 1: Write the failing tests** (fixture folders built in `tmp_path`)

```python
@pytest.mark.parametrize("name,expected", [
    ("cat_outfit_goth.csv",              ("outfit", "goth", "", [], "")),
    ("cat_novaskyrift_outfit_og.csv",    ("outfit", "nova", "og", [], "")),
    ("cat__miami_pose.csv",              ("pose", "miami", "", [], "")),
    ("cat__miami_jewlery.csv",           ("jewelry", "miami", "", [], "")),
    ("cat_courtesan _skin.csv",          ("skin", "courtesan", "", [], "")),
    ("cat_vintage_fashion_hair_makeup.csv", ("hairmakeup", "vintage", "fashion", [], "")),
    ("cat_clothing_goth_nsfw.csv",       ("outfit", "goth", "", ["nsfw"], "")),
    ("cat_abstract_horizon_treatments.csv", ("", "abstract", "horizon-treatments", [], "needs slot")),
    ("cat_bodytype_generic_PG13.csv",    ("bodytype", "generic", "", ["pg13"], "")),
    ("cat_hair_generic.csv",             ("hair", "generic", "", [], "")),
])
def test_guess_slot_theme(name, expected): ...

def test_guess_xcards():
    assert guess_slot_theme("xcards_aio_categories/2G_Girl/Hair/Colors/blonde.csv") == \
        ("hair", "xcards", "colors-blonde", ["xcards"], "")
    assert guess_slot_theme("xcards_aio_categories/9B_BDSM/gear.csv")[3] == ["xcards", "nsfw"]
    assert guess_slot_theme("xcards_aio_categories/7R_Randomizer/x.csv")[4] == "needs slot"

def test_propose_counts_headerless_first_piece(tmp_path):   # file "a\nb\n" -> pieces == 2
def test_propose_marks_duplicates(tmp_path):                # identical files -> one keep, one skip+duplicate_of
def test_propose_renames_collisions(tmp_path):              # outfit_nova + novaskyrift_outfit (different content) -> variant "2" + note
def test_write_review_has_bom_and_columns(tmp_path):        # bytes start with b"\xef\xbb\xbf"; header row exact
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_organize_packs.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement the functions and the `propose` CLI** in `modular_builder/tools/organize_packs.py` (import `packlib` via `sys.path` from the script's parent's parent; `argparse` sub-commands `propose` and `apply`, `apply` stubbed until Task 3).

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest tests/test_organize_packs.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modular_builder/tools/organize_packs.py tests/test_organize_packs.py
git commit -m "Modular Builder: cleanup script proposes slot/theme per legacy CSV"
```

---

### Task 3: Cleanup — apply

**Files:**
- Modify: `modular_builder/tools/organize_packs.py`
- Test: `tests/test_organize_packs.py`

**Interfaces:**
- Consumes: `ReviewRow`, `write_review`, `propose` (Task 2); `parse_pack_text` (Task 1).
- Produces:
  - `read_review(path: Path) -> list[ReviewRow]` — tries `utf-8-sig`, then `cp1252`.
  - `validate(rows: list[ReviewRow]) -> list[str]` — error messages; empty list means OK.
  - `apply(rows: list[ReviewRow], categories_dir: Path, packs_dir: Path, force: bool = False) -> dict` — returns `{"packs_written": int, "pieces_in": int, "pieces_out": int}`.
  - CLI: `organize_packs.py apply [--review FILE] [--categories DIR] [--packs DIR] [--force]`, exit code 1 with the messages on any validation error.

**Rules:**
- `validate`: every `keep`/`merge` row needs slot and theme matching `^[a-z0-9-]+$` (variant `^[a-z0-9-]*$`); two `keep` rows may not share a target; a `merge` row must share its target with exactly one `keep` row; unknown actions are errors.
- Output file: `packs/<slot>/<theme>[.<variant>].csv` = `prompt_piece` line, `# tags: …` line if any tags (union of merged rows' tags), then pieces in source order, exact duplicates (after trim) dropped, `\n` line endings, UTF-8 without BOM.
- Foreign-file guard: before writing, list files under `packs_dir` that are not targets of this review; if any and not `force` → raise `SystemExit` listing them. Otherwise delete `packs_dir` and rebuild.
- No-piece-lost check: every piece of every `keep`/`merge` source must appear in its target file; otherwise raise with the source and the missing piece.
- `categories_dir` is never written.

- [ ] **Step 1: Write the failing tests**

```python
def test_apply_writes_pack_with_header_and_tags(tmp_path)    # file text == "prompt_piece\n# tags: nsfw\na\nb\n"
def test_apply_merge_unions_pieces_and_tags(tmp_path)        # keep + merge rows -> one file, dupes dropped once
def test_validate_rejects_missing_slot_and_double_target(tmp_path)
def test_apply_refuses_foreign_files_without_force(tmp_path) # packs/outfit/hand_made.csv present -> SystemExit mentioning it
def test_apply_never_touches_categories(tmp_path)            # mtimes and bytes of categories/ unchanged
def test_read_review_cp1252(tmp_path)                        # review written with encoding="cp1252" containing "é" reads back
def test_roundtrip_propose_review_apply(tmp_path)            # propose -> write_review -> read_review -> apply; pieces_out == unique pieces_in
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_organize_packs.py -v`
Expected: the new tests FAIL

- [ ] **Step 3: Implement `read_review`, `validate`, `apply` and the `apply` CLI**

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest tests/test_organize_packs.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modular_builder/tools/organize_packs.py tests/test_organize_packs.py
git commit -m "Modular Builder: cleanup apply writes packs/ from the reviewed table"
```

---

### Task 4: Server API

**Files:**
- Create: `modular_builder/builder_server.py`
- Modify: `modular_builder/start_server.py` (use `builder_server`, open v2 page, print both URLs)
- Test: `tests/test_builder_server.py`

**Interfaces:**
- Consumes: `list_packs` (Task 1).
- Produces:
  - `make_server(base_dir: Path, port: int = 0) -> http.server.ThreadingHTTPServer` bound to `("127.0.0.1", port)`; static files served from `base_dir` exactly as `SimpleHTTPRequestHandler` does (directory listings included, the legacy page relies on them); CORS headers removed.
  - `GET /api/packs` → `200 {"packs": [...list_packs(base_dir / "packs")...]}` (`[]` if no `packs/`).
  - `POST /api/save-batch` body `{"path": str, "mode": "overwrite"|"append", "lines": [str]}` → `200 {"written": int, "path": str}`; `400 {"error": str}` for: non-absolute path, not ending `.txt` (case-insensitive), missing folder, bad mode, `lines` not a list of strings. Lines are stripped of `\r`/`\n`, empty ones dropped, written UTF-8 one per line with trailing `\n`; append inserts `\n` first if the existing file is non-empty and doesn't end with one.
  - `GET /api/recipes` → `{"recipes": [names, sorted, excluding "_last"]}`; `GET /api/recipes/<name>` → the JSON or 404; `PUT /api/recipes/<name>` (JSON body) → `200 {"saved": name}`; `DELETE /api/recipes/<name>` → `200 {"deleted": name}` or 404. Name URL-decoded and checked against `^[A-Za-z0-9 _-]{1,64}$` (`_last` matches); else 400. Files: `base_dir / "recipes" / f"{name}.json"` (folder created on first save).
  - Any POST/PUT/DELETE whose `Origin` header is present and not `http://127.0.0.1:<port>` or `http://localhost:<port>` → 403.
  - `start_server.main()` keeps the port search from 8000, calls `make_server(script_dir, port)`, opens `http://127.0.0.1:<port>/modular_builder_v2.html`, prints that and the legacy page URL.

- [ ] **Step 1: Write the failing tests** (fixture: start `make_server(tmp_path, 0)` in a daemon thread, talk with `urllib.request`)

```python
def test_binds_loopback(server): assert server.server_address[0] == "127.0.0.1"
def test_api_packs_lists_fixture(server, base)            # packs/outfit/nova.csv -> one entry with pieces
def test_static_file_still_served(server, base)           # GET /categories/x.csv returns its bytes
def test_save_batch_overwrite(server, tmp_path)           # file == "a\nb\n"; response written == 2
def test_save_batch_append_no_trailing_newline(server, tmp_path)  # existing "old" -> "old\na\n"
def test_save_batch_path_with_spaces(server, tmp_path)    # folder "my prompts ü" works
@pytest.mark.parametrize("bad", ["relative.txt", "C:/x/out.csv", "C:/no/such/dir/out.txt"])
def test_save_batch_rejects(server, bad)                  # 400 with "error"
def test_save_batch_rejects_foreign_origin(server, tmp_path)  # Origin: http://evil.example -> 403, no file
def test_recipe_roundtrip(server, base)                   # PUT, list, GET equal, DELETE, GET 404
@pytest.mark.parametrize("name", ["..%2Fx", "a/b", "x" * 65])
def test_recipe_bad_names(server, name)                   # 400 (or 404 for a/b path routing) and nothing written outside recipes/
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_builder_server.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `builder_server.py` and update `start_server.py`**

Handler built by a factory closing over `base_dir` (pass `directory=str(base_dir)` to `SimpleHTTPRequestHandler`). Silence per-request logging except errors.

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest tests/test_builder_server.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modular_builder/builder_server.py modular_builder/start_server.py tests/test_builder_server.py
git commit -m "Modular Builder: local API for packs, save-batch and recipes (127.0.0.1 only)"
```

---

### Task 5: Page logic (`builder_core.js`)

**Files:**
- Create: `modular_builder/builder_core.js`
- Create: `modular_builder/tests_js/builder_core.test.mjs`
- Create: `tests/test_builder_core_js.py` (runs `node --test modular_builder/tests_js`; `pytest.skip` if `node` is not on PATH)

**Interfaces:**
- Consumes: pack dicts from `/api/packs` (Task 4): `{slot, theme, variant, tags, path, count, pieces}`.
- Produces (attached to `globalThis.BuilderCore` and `module.exports` when present):
  - `ALWAYS_SHOWN = ["generic", "base"]`
  - `visiblePacks(packs, slot, filter)` → packs of `slot` passing `filter = {themes: string[], includeTags: string[], excludeTags: string[]}`; `themes: []` = all; packs whose theme is in `ALWAYS_SHOWN` ignore `themes` (tag filters still apply); a pack passes `includeTags` if it has at least one of them (empty = no constraint) and fails if it has any of `excludeTags`.
  - `poolFor(packs, slot, choice, filter)` → `choice === "*"` → `visiblePacks(...)`; otherwise `[pack]` whose `path === choice` regardless of filter, or `[]` if no such pack.
  - `mulberry32(seed) -> () => number` (deterministic RNG for tests).
  - `createDrawer(rng) -> {draw(pool) -> string, reset()}` — picks a pack uniformly among pool packs with ≥1 piece, then a piece from that pack without replacement (per pack `path`), refilling that pack's bag when empty; returns `""` for an empty pool.
  - `composePrompt(recipe, values) -> string` — `recipe.slots` in order; skip `enabled === false`; value = `slot.text` when `slot.slot === "_free"`, else `values[slot.id]`; trim, drop empties, join `", "`.
  - `makeBatch(recipe, packs, count, rng, current) -> string[]` — one drawer per batch; for each line, each enabled non-free slot: locked → `current[id]`, else `draw(poolFor(packs, slot.slot, slot.pack, recipe.filter))`; returns exactly `count` strings (lines may be shorter when pools are empty).
- Recipe shape (also what Task 6 saves): `{name, slots: [{id, slot, pack, enabled, locked, piece, text}], filter: {themes, includeTags, excludeTags}, batch: {count, mode, path}}`; `pack` is a pack `path` or `"*"`; `slot === "_free"` means a free-text slot using `text`.

- [ ] **Step 1: Write the failing tests** (`node:test` + `node:assert/strict`)

```js
test("generic/base always shown under a theme filter")      // filter {themes:["nova"]} keeps outfit/generic, drops outfit/miami
test("excludeTags hides nsfw; includeTags requires one")
test("poolFor returns [] for a missing pack")
test("star pool picks pack first, so small packs appear")   // packs of 2 and 300 pieces, 400 draws -> small pack drawn 150..250 times
test("no repeats within a pack until exhausted")            // pack of 5, 5 draws -> 5 distinct; 6th draw allowed repeat
test("draw from empty pool returns empty string")
test("composePrompt follows recipe order, skips disabled/empty, uses free text")
test("makeBatch keeps locked slots and returns count lines") // count 10 with one empty-pool slot -> 10 lines
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_builder_core_js.py -v`
Expected: FAIL (node reports missing module)

- [ ] **Step 3: Implement `builder_core.js`** (plain ES2020, no imports, wrapped so it works both as a browser `<script>` and via `require`/`createRequire` in the `.mjs` test)

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest tests/test_builder_core_js.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modular_builder/builder_core.js modular_builder/tests_js tests/test_builder_core_js.py
git commit -m "Modular Builder: page logic (filters, star pools, no-repeat draws, batches)"
```

---

### Task 6: The v2 page

**Files:**
- Create: `modular_builder/modular_builder_v2.html` (loads `builder_core.js`)
- Verified by hand in the browser pane against a temp fixture (Step 2), then against the real packs in Task 7.

**Interfaces:**
- Consumes: `/api/packs`, `/api/save-batch`, `/api/recipes*` (Task 4); everything in `BuilderCore` (Task 5); recipe shape (Task 5).

**What it must do (layout "recipe strip + rows", spec §4):**
- Top bar: recipe dropdown (from `/api/recipes`), Save, Save as…, Delete; theme buttons (every theme in `/api/packs`, multi-select, "All" clears); tag filter (per tag: off / include / exclude).
- Recipe strip: one chip per recipe slot in order; native HTML5 drag to reorder; click toggles enabled (struck through when off); `×` removes; `+ slot` menu lists every slot from `/api/packs` plus "Free text". A slot may appear twice.
- Rows (strip order): slot name; pack `<select>` with first option `★ all <theme(s)> packs` / `★ all packs` (value `"*"`) then that slot's visible packs grouped by theme (`<optgroup>`), label `theme · variant` + `(count)`; current piece (click → popover listing the pool's pieces to pick by hand); 🎲 re-roll; 🔒 lock. Free-text rows show a text input instead. A recipe pack path not in `/api/packs` shows the row as "missing pack" (red) and contributes nothing. A row whose chosen pack is hidden by the current filter keeps it and is shown dimmed. Row 🎲 uses one long-lived drawer per page so repeated clicks cycle through a pack before repeating.
- Live prompt (`composePrompt`), Shuffle all (re-rolls unlocked rows), Copy.
- Batch bar: count (default 50), overwrite/append, path input; Save batch → `makeBatch` → `POST /api/save-batch`; status line shows `✓ N written to <path> HH:MM` or the server's `error`.
- Persistence: Save/Save as PUTs the current recipe (shape from Task 5); every change also PUTs `_last` (debounced ~500 ms); on load, open `_last` if present, else a default recipe `quality → subject → outfit → pose → setting → lighting` all `"*"`.
- Dark theme in the spirit of the legacy page; no external fonts/libraries.

- [ ] **Step 1: Build the page.**

- [ ] **Step 2: Verify in the browser pane** — start `make_server` on a temp base dir holding a copy of the page, `builder_core.js` and a fixture `packs/` (outfit/nova, outfit/nova.og, outfit/generic, pose/miami with `# tags: nsfw`, quality/base), open `http://127.0.0.1:<port>/modular_builder_v2.html`, and check each:
  1. Theme "nova" → outfit dropdown shows nova, nova·og and generic; pose row's dropdown shows nothing but ★ (miami hidden), quality still shows base.
  2. Exclude `nsfw` → miami gone even with "All".
  3. Drag `pose` before `outfit` → prompt order changes accordingly.
  4. Lock outfit, Shuffle all ×3 → outfit piece unchanged, others change.
  5. Save batch 20 → file has 20 lines; append 5 → 25 lines.
  6. Save as "Test", reload page → same recipe restored (via `_last`); recipe dropdown lists "Test".
  7. Edit `recipes/Test.json` to point a slot at `packs/outfit/gone.csv`, reload → row shows "missing pack", prompt skips it, no console errors.
  8. Bad path (`relative.txt`) → status shows the server's error.

Expected: all 8 pass; `read_console_messages` shows no errors.

- [ ] **Step 3: Commit**

```bash
git add modular_builder/modular_builder_v2.html
git commit -m "Modular Builder v2 page: recipe strip, filtered pack rows, save batch to path"
```

---

### Task 7: Real cleanup run, docs and release

**Files:**
- Create: `modular_builder/packs/**` (generated), `modular_builder/tools/pack_review.csv` (kept in git as the record of the user's decisions)
- Modify: `modular_builder/README.md`, `modular_builder/GETTING_STARTED.md`, `modular_builder/TECHNICAL.md`, `modular_builder/CHANGELOG.md`, `VERSION.md`, `ROADMAP.md`, `.gitignore`

- [ ] **Step 1: Propose on the real collection**

Run: `python modular_builder/tools/organize_packs.py propose`
Expected: totals print **693 files**; duplicate files skipped ≥ 26 (27 identical groups; exact number printed); first pieces recovered = number of header-less legacy files (194 at spec time); "needs slot" rows listed. Commit `pack_review.csv`.

- [ ] **Step 2: Hand the review table to the user — STOP here until they say it's done.** Tell them the path, that it opens in Excel, which columns to edit (`slot`, `theme`, `variant`, `tags`, `action`), and list the `needs slot` rows and the proposed theme families (nova, vintage, xcards…).

- [ ] **Step 3: Apply**

Run: `python modular_builder/tools/organize_packs.py apply`
Expected: exit 0; prints packs written and `pieces_out` = unique pieces of kept sources; `git status` shows nothing changed under `modular_builder/categories/`.

- [ ] **Step 4: Real-data check** — `python modular_builder/start_server.py`, open v2, build a recipe with the user's real themes, Save batch to the user's ComfyUI prompt file path (ask them for it), confirm the file content. The user confirms the ComfyUI node reads it.

- [ ] **Step 5: Docs and release**
  - `modular_builder/README.md`, `GETTING_STARTED.md`, `TECHNICAL.md`: packs format, cleanup commands, v2 page and API; legacy page marked legacy.
  - `modular_builder/CHANGELOG.md`: `## Version 3.0 - Packs & Recipes` entry (packs layout, cleanup script, first-piece fix, recipes with drag order, theme/tag filter, ★ pools, no-repeat batches, save batch to path, 127.0.0.1-only server).
  - `VERSION.md`: Modular Builder **v3.0.0**; repository **3.12.0**, dated, with a "What's New in 3.12" block linking the spec and this plan.
  - `ROADMAP.md`: open item "Retire `modular_prompt_builder.html` and `categories/` once v2 is proven".
  - `.gitignore`: add `.superpowers/` and `modular_builder/recipes/_last.json`.

- [ ] **Step 6: Full suite**

Run: `python -m pytest`
Expected: all new tests pass; report any failures that were already there (known: `tests/test_extract_primary_checkpoint.py` fails to collect — pre-existing).

- [ ] **Step 7: Commit**

```bash
git add modular_builder/packs modular_builder/tools/pack_review.csv modular_builder/*.md VERSION.md ROADMAP.md .gitignore
git commit -m "Modular Builder 3.0: cleaned packs, docs, version 3.12.0"
```
