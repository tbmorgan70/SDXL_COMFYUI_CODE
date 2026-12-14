# Modular Builder v2 — design (2026-12-13)

## Why
The modular prompt builder (`modular_builder/modular_prompt_builder.html`) makes random prompts from
CSV "prompt piece" files. The user types/picks, the builder writes a batch `.txt`, and a ComfyUI workflow
reads that file one line per run ("Text Load Line From File", stepping through or randomizing).

It has drifted out of daily use because it is slow and messy to drive:

- **Every slot's dropdown lists all 693 piece files** (182 hand-made top-level files, 12 in
  `categories/combine_relabel/`, 499 converted xcards files), so choosing a pack means scrolling a huge list.
- **Two naming schemes clash.** Slot-first (`cat_outfit_goth.csv`) and theme-first
  (`cat_novaskyrift_outfit_og.csv`, `cat__miami_pose.csv`). The labeler assumes the second `_` part is the
  slot, so theme-first files show as "Novaskyrift – Outfit og" or " – Miami pose".
- **123 files have no `prompt_piece` header** (corrected from 194 during the build), and `parseCSV` always skips line 1, so each of those files
  silently loses its first piece (e.g. `cat_outfit_nova.csv` never offers
  "long black utility coat with luminous trim").
- **27 sets of byte-identical files** (e.g. `cat_outfit_nova.csv` = `cat_outfit_nova_obsidian.csv`) and
  typos in names (`jewlery`, `hairakeup`, `pallette`, `cat_courtesan _skin.csv` with a space).
- **Ten fixed slots in a fixed order.** Pose, expression, lighting, camera, palette… have pieces but no
  slot; base prompt is always first and quality tags always last.
- **Batches download** as `cyberpunk_prompts_<timestamp>.txt` into Downloads; the user then moves and
  renames each one to where the ComfyUI node reads it.

The user wants the collection cleaned and standardized, picking made fast, the prompt order chosen per
recipe, and a quicker layout. The builder stays a **standalone browser page**; it is not moving into the
Sorter.

## Goals
- One standard layout for prompt pieces: every pack has exactly one **slot** and one **theme**, plus
  optional **tags**.
- A one-time, reviewable cleanup that produces that layout from today's `categories/` without losing a
  piece.
- A new builder page where:
  - the prompt is built from a **recipe**: an ordered list of slots the user drags to reorder, toggles,
    adds and removes, saved and loaded by name;
  - each slot's pack dropdown lists **only that slot's packs**, grouped by theme;
  - a **theme / tag filter** narrows every slot's dropdown at once;
  - each slot row has re-roll (🎲) and lock (🔒);
  - **Save batch** writes N prompts straight to a file path the user sets (remembered per recipe), in
    overwrite or append mode — no Downloads, no renaming.
- Batches avoid repeating a piece within a slot until that slot's pool is used up.

## Non-goals
- Integration with the Sorter or the Dataset Builder (discussed and dropped by the user: the builder's
  input is the user and its output is the ComfyUI workflow).
- Per-piece weights.
- Changing the user's ComfyUI workflows or nodes.
- Sending prompts to ComfyUI's API / queueing runs.
- sd-dynamic-prompts syntax (`{a|b}`, `__wildcard__`) inside pieces.

## Anti-goals
- Losing or altering a piece's text during cleanup (other than trimming whitespace / outer quotes).
- Breaking the old page before the new one is proven: `categories/` and `modular_prompt_builder.html`
  stay untouched.
- A save endpoint that other machines on the network can reach, or that can write outside the
  user-chosen output file.
- Renaming or moving anything without the user approving it in the review table first.

## Approaches considered
**Where labels live**
- **A. Folders and filenames (chosen).** `packs/<slot>/<theme>.csv`; tags on an optional first line.
  Visible in Explorer, a new pack is just a dropped file, nothing separate to keep in sync. A pack belongs
  to one slot.
- B. A `manifest.json` mapping existing files to slot/theme/tags. Nothing renamed, but every new CSV needs a
  manifest entry and the two drift apart.

**How the page is built**
- **New page beside the old one (chosen).** Same stack — one self-contained HTML file served by
  `start_server.py`. Old page keeps working until the new one is proven. Recipes, filtered dropdowns and
  save-to-path replace most of the old page anyway.
- Rework the old page in place: least new code, but its ten hard-coded slot blocks and fixed order would
  be torn out.
- Qt window inside the Sorter: ruled out — the user wants it standalone.

**Layout** — three mockups shown (recipe strip + rows; slot sidebar + piece browser; prompt-as-tokens).
The user picked **recipe strip + rows**.

## Decided with the user
- Builder stays standalone; no Sorter integration.
- Labels: folders and filenames (approach A).
- New page beside the old one.
- Layout: recipe strip + rows (described below).
- The slot order is chosen per recipe, and quality tags / base prompt are ordinary slots that can sit
  anywhere.
- Batches save straight to the file ComfyUI reads.
- Accepted proposals: cleanup writes a new `packs/` tree and leaves `categories/` alone; xcards packs map by
  their section folders and carry an `xcards` tag; a slot can draw from "all packs in this theme"; no
  repeats within a slot in a batch.

## Design

### 1. Pack format
```
modular_builder/packs/
  outfit/
    nova.csv
    spacetime.csv
    generic.csv
    goth.csv               # "# tags: nsfw" inside — variants are tags, not themes
  pose/
    miami.csv
  quality/
    base.csv
  ...
```
- **Slot** = folder name. Filename = `<theme>.csv` or `<theme>.<variant>.csv`. **Theme** is the part
  before the first `.` and is what the theme filter and the ★ pool use, so one theme spans several packs
  per slot (`outfit/nova.csv`, `outfit/nova.og.csv`, `outfit/nova.obsidian.csv` are all theme `nova`).
  All parts lower-case, words joined with `-` (`vintage-70s`, `xcards.hair-colors`). *(Builder-check
  answer, my call: a family rule was needed or "★ all Nova" would pool one pack and xcards alone would
  produce ~500 theme buttons. Every xcards pack is theme `xcards` with a variant.)*
- Themes `generic` and `base` are **always shown** whatever the theme filter says, so slots such as
  quality, camera and lighting never go empty when a filter is on. *(Builder-check answer, my call.)*
- One piece per line. Line 1 may be the header `prompt_piece` (kept for compatibility, ignored).
- Optional tags line, anywhere before the first piece: `# tags: nsfw, closeup` (comma-separated,
  lower-case). Any other line starting with `#` is a comment and ignored.
- Blank lines are ignored; outer double quotes are stripped; pieces are trimmed.
- Variants that today live in the filename (`_nsfw`, `_PG13`, `_full`) become **tags**, not themes, where
  the cleanup can tell; if two packs would then collide on the same `<slot>/<theme>.csv`, they are merged
  only if the user ticks "merge" in the review table, otherwise the second gets a suffix (`goth-2`).
- Slot names: the cleanup proposes a fixed starting vocabulary — `quality, base, subject, bodytype, race,
  age, expression, emotion, eyes, hair, makeup, hairmakeup, skin, outfit, footwear, accessories, jewelry,
  weapon, pose, action, setting, scene, lighting, camera, lens, palette, mood, vibe, style, artreference,
  visualfx, texture, medium, composition, details` — and the user can type any other in the review table.
  A new folder under `packs/` is a new slot; nothing is hard-coded in the page.

### 2. Cleanup (one-time, reviewable)
A Python script `modular_builder/tools/organize_packs.py`, run in two steps.

**Step 1 — propose.** Reads every `.csv` under `categories/` (recursively) and writes
`modular_builder/tools/pack_review.csv` (opens in Excel) plus a printed summary. One row per source file:

| source | pieces | proposed_slot | proposed_theme | proposed_tags | action | duplicate_of | note |
|---|---|---|---|---|---|---|---|

- `pieces` counts pieces *including* the first line when it is not `prompt_piece` (the lost-piece fix).
- **Duplicates:** byte-identical or same-pieces-after-normalising files → one row `action=keep`, the rest
  `action=skip`, `duplicate_of` pointing at the kept one.
- **Slot/theme guess:** split the name on `_`, drop `cat`/`x`, fix known typos
  (`jewlery→jewelry`, `hairakeup→hairmakeup`, `pallette→palette`, stray spaces/double underscores), then
  take the first token that is in the slot vocabulary as the slot and the remaining tokens as the theme
  (`cat_novaskyrift_outfit_og` → `outfit` / `novaskyrift.og`; `cat__miami_pose` → `pose` / `miami`).
  The first remaining token is the theme, the rest the variant; a short alias list folds obvious families
  (`novaskyrift`, `nova` → `nova`; `vintage_70s`, `vintage_fashion` → `vintage`), and the user can change
  any theme in the review table.
  No slot token → `proposed_slot` blank and `note=needs slot`.
- **xcards:** `xcards_aio_categories/<Section>/<Sub>/.../<file>.csv` → slot from a small section map
  (`2G_Girl/Hair/* → hair`, `2G_Girl/Makeup/* → makeup`, `3C_Clothing/Footwear/* → footwear`,
  `3C_Clothing/* → outfit`, `4P_Pose → pose`, `5L_Locations → setting`, `1Q_Quality → quality`, …);
  theme `xcards`, variant `<sub-path>-<file>` shortened; tags always include `xcards`, plus `nsfw` for the NSFW
  sections. Unmapped sections → `needs slot`.
- `combine_relabel/` files are proposed like the top-level ones.

The user edits `proposed_*` / `action` in Excel and saves.

**Step 2 — apply.** `organize_packs.py --apply` reads the edited review file, refuses to run if any
`keep` row lacks a slot or theme or two `keep` rows target the same file (unless marked `merge`), then
writes `packs/<slot>/<theme>.csv` with a `prompt_piece` header, a `# tags:` line when there are tags, and
the de-duplicated pieces (order preserved, exact duplicates within a pack removed). It prints a
before/after count of pieces per source and fails loudly if any kept source's pieces are missing from the
output. `categories/` is not modified. Re-running `--apply` rebuilds `packs/` from scratch (after
confirming, since hand-added packs would be lost — it lists any file in `packs/` that did not come from
the review file and stops unless `--force`).

### 3. Server (`start_server.py`)
- Bind to **127.0.0.1 only** (today it binds all interfaces).
- Keep serving static files (the pages, `packs/`, `categories/`) exactly as now.
- `GET /api/packs` → JSON list of every pack: `{slot, theme, tags, path, count}`; the page no longer needs
  to scrape directory listings.
- `POST /api/save-batch` with JSON `{path, mode: "overwrite"|"append", lines: [...]}`:
  - `path` must be absolute and end in `.txt`; its folder must exist; otherwise 400 with a clear message.
  - Writes UTF-8, one prompt per line, newline-terminated; append adds after a newline if the file does
    not end with one.
  - Returns `{written, path}`.
  - Only requests whose `Origin`/`Host` is the local server are accepted.
- Recipe endpoints as in §4 (recipe storage); writes stay inside `modular_builder/recipes/`.
- Open `modular_builder_v2.html` by default at `http://127.0.0.1:<port>/`; print both page URLs.
- `START_SERVER.bat` unchanged apart from any path it needs.

### 4. Page (`modular_builder/modular_builder_v2.html`) — layout "recipe strip + rows"
```
Recipe: [Nova pin-up ▾] [Save] [Save as…] [Delete]      Theme: (All)(Nova)(Miami)(70s)…  Tags: [nsfw ▾]
Order ⇄  [quality][subject][outfit][pose][setting][lighting][camera̶]  [+ slot]
─────────────────────────────────────────────────────────────────────────────
quality   [quality / base ▾]       masterpiece, best quality, ultra detailed     🎲 🔒
subject   [bodytype / nova ▾]      lean athletic woman, scarred shoulders         🎲 🔓
outfit    [outfit / ★ all Nova ▾]  long black utility coat with luminous trim     🎲 🔓
…
─────────────────────────────────────────────────────────────────────────────
<live prompt>                                                  [🎲 Shuffle all] [Copy]
Batch [50] [overwrite ▾] → [D:\…\prompts\nova_pinup.txt] [Save batch]     ✓ 50 written 14:02
```
- **Recipe strip:** one chip per slot in the recipe, in prompt order. Drag to reorder; click toggles
  on/off (off = struck through, skipped in prompt and batch); `×` on hover removes; `+ slot` offers every
  slot folder plus **Free text** (a slot whose value is typed, e.g. a base prompt like `1girl, solo`).
  A slot may appear more than once in a recipe.
- **Rows:** one per recipe slot in strip order. Pack dropdown lists only that slot's packs, grouped by
  theme, filtered by the theme/tag filter, with a first entry **★ all <theme> packs** (or **★ all packs**
  when the filter is All) that pools every visible pack for that slot. Shows the current piece (click to
  open a short list of the pack's pieces to pick one by hand), 🎲 re-roll, 🔒 lock.
- **Theme filter:** buttons for every theme that exists; multi-select; "All" clears. **Tag filter:**
  include/exclude per tag (e.g. hide `nsfw`, hide `xcards`). Changing the filter does not change a
  locked row; an unlocked row whose pack is now hidden keeps its pack until the next re-roll (shown dimmed).
- **Prompt:** pieces joined with `, ` in strip order, skipping off/empty slots. Copy button.
- **Batch:** count, overwrite/append, path (remembered per recipe, last value prefilled), Save batch →
  `POST /api/save-batch`; status line shows the result or the server's error. Each batch line re-rolls
  every unlocked, enabled slot.
- **★ pool draw:** pick a pack first (each visible pack equally likely), then a piece from it, so a
  10-line hand-made pack isn't drowned by a 300-line xcards pack. *(Builder-check answer, my call.)*
- **No repeats:** within one batch, each pack draws its pieces without replacement, reshuffling only when
  that pack is exhausted. Same rule for repeated 🎲 clicks on one row (cycles before repeating).
- **Recipe storage:** recipes are **files** — `modular_builder/recipes/<name>.json`, read and written
  through the server (`GET /api/recipes`, `GET/PUT/DELETE /api/recipes/<name>`; names limited to letters,
  digits, space, `-`, `_`). No `localStorage`, so recipes and remembered save paths don't vanish when the
  server lands on another port or the page is opened as `localhost` vs `127.0.0.1`, and they can be
  backed up or committed. *(Builder-check answer, my call.)* A recipe stores: name, slot list (slot, pack
  or ★-pool, enabled, locked, locked piece, free text), theme/tag filter, batch count, mode, path.
  The page remembers the last-opened recipe in the server too (`recipes/_last.json`).
- Styling: dark theme in the spirit of the old page; no external libraries or CDN (works offline).

### 5. Docs and release
- `modular_builder/README.md`, `GETTING_STARTED.md`, `TECHNICAL.md`: describe packs, the cleanup and the
  new page; mark `modular_prompt_builder.html` as the legacy page.
- `modular_builder/CHANGELOG.md`: new **3.0** entry. `VERSION.md`: Modular Builder → **v3.0.0**, repo
  version bump per the repo's habit. `ROADMAP.md`: record retiring the legacy page and `categories/` as an
  open item once the user is happy with v2.
- `.gitignore`: add `.superpowers/`.

### 6. Testing
- `tests/test_organize_packs.py` (pytest, the repo's existing runner): name parsing (slot-first,
  theme-first, double underscore, typos, spaces), header/no-header piece counting (the lost first piece is
  kept), duplicate detection, xcards section mapping, collision handling, `--apply` refusing incomplete
  rows, and the "no piece lost" check — all on small fixture folders under `tmp_path`.
- Server tests: `/api/packs` output on a fixture `packs/` (theme/variant split); `/api/save-batch`
  overwrite, append, bad path, non-`.txt`, missing folder; recipe save/load/delete and rejected names
  (`..`, slashes); server bound to 127.0.0.1.
- Page logic (ordering, pooling, no-repeat draw, prompt join) kept in plain functions inside the HTML
  `<script>` and exercised by a small Node-free check: either a pytest that loads the page in the built-in
  browser, or a manual checklist run in the browser pane — builder's choice, stated in the plan.
- Real-data check: run step 1 on the real `categories/`, confirm counts (693 files in, 27 duplicate groups
  skipped, 122 first pieces recovered — 123 header-less files, one of them empty), apply, open v2, build a recipe, save a batch to a real path, and
  confirm the ComfyUI node reads it.

## Left to the builder
- Exact slot vocabulary details and the full xcards section map (the review table lets the user fix
  anything).
- Drag-and-drop implementation (native HTML5 drag is fine).
- How the review CSV handles Excel's encoding (write UTF-8 with BOM so Excel shows accents correctly).
- Visual details beyond the layout above.
