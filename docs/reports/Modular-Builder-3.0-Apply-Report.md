# Modular Prompt Builder 3.0 — Apply Report

Status: **Phase 3.0-Apply complete, except the ComfyUI node check, which is waiting on the user.**
- **Packs:** the planner's section C decisions and theme merges are applied, and the real `packs/` is built and
  committed: 660 packs, 27,320 pieces, nothing lost, `categories/` unchanged.
- **Test batch:** a 10-line batch was saved through the page as a new file in the user's prompt folder.
- **Review:** a fresh reviewer went over the whole branch. Its three important findings are fixed test-first,
  together with two cheap minor ones.
- **Tests:** the full suite is green (487 passed, 2 skipped).
- **Not merged or pushed.** Updated December 19, 2026.

## A. Baseline re-check

| Item | Expected | Found |
|---|---|---|
| Branch | `worktree-modular-builder-v2`, not merged/pushed | Same. 11 commits ahead of `main`, 0 behind |
| HEAD | `3366f8b` on `e45bdbd` | Same |
| Working tree | clean | Clean (`git status --short` empty) |
| `pack_review.csv` | 693 rows, 53 needs-slot | 693 rows (keep 662 / skip 31), 53 needs-slot. **Not edited since `e5d246f`** (`git diff` empty) |
| `packs/` | not yet built | absent |
| Legacy | `modular_prompt_builder.html`, `categories/` untouched | Same |
| Full suite | 472 passed, 2 skipped, crop-favorites Tk failures | **474 passed, 2 skipped, 0 failed.** The known `test_crop_favorites` Tk failures did not happen this run. They depend on test order, so they may come back. |

## B. Pack apply

### Tooling

`organize_packs.py` has a new tested **`decide`** step, so no cell was edited by hand. It reads a decisions
CSV, folds themes with `--merge OLD=NEW`, rewrites `pack_review.csv`, and prints every row it generated. The
planner's 53 decisions are recorded in `modular_builder/tools/planner_decisions_3.0-apply.csv`. Command used:

```
python modular_builder/tools/organize_packs.py decide --decisions modular_builder/tools/planner_decisions_3.0-apply.csv --merge ultra1=ultra --merge cyber=cyberpunk --merge space=spacetime --merge time=spacetime --merge biomechanicalscape=abstract --merge geologicdreams=abstract --merge psychogeography=abstract --merge retrofuture=abstract --merge earthsynthetic=abstract --merge glitchpastel=abstract
```

### Rows changed

| | keep | skip | merge | total |
|---|---|---|---|---|
| Before | 662 | 31 | 0 | 693 |
| After | 660 | 33 | 0 | 693 |

**65 rows changed:**
- 53 are planner decisions. 51 now have a slot. Two were dropped as `skip`: `ProPhoto/negeffects` and
  `Terms/creative`. `cat_abstract_printmaking_effects` went to `markmaking`, as the planner asked.
- 12 are theme-merge rows.

### Every generated theme-merge row

```
source,slot,theme,variant,tags,action,old_theme,old_variant,note
cat_accessories_space.csv,accessories,spacetime,space,,keep,space,,
cat_accessories_space_nsfw.csv,accessories,spacetime,space-nsfw,nsfw,keep,space,nsfw,
cat_accessories_time.csv,accessories,spacetime,time,,keep,time,,
cat_accessories_time_nsfw.csv,accessories,spacetime,time-nsfw,nsfw,keep,time,nsfw,
cat_bodytype_ultra1.csv,bodytype,ultra,ultra1,,keep,ultra1,,
cat_palette_earthsynthetic.csv,palette,abstract,earthsynthetic,,keep,earthsynthetic,,
cat_palette_glitchpastel.csv,palette,abstract,glitchpastel,,keep,glitchpastel,,
cat_setting_cyber.csv,setting,cyberpunk,cyber,,keep,cyber,,
cat_subject_biomechanicalscape.csv,subject,abstract,biomechanicalscape,,keep,biomechanicalscape,,
cat_subject_geologicdreams.csv,subject,abstract,geologicdreams,,keep,geologicdreams,,
cat_subject_psychogeography.csv,subject,abstract,psychogeography,,keep,psychogeography,,
cat_subject_retrofuture.csv,subject,abstract,retrofuture,,keep,retrofuture,,
```

**Clashes caused by merges: none.** The two earlier clash renames became `accessories/spacetime.space-nsfw` and
`accessories/spacetime.time-nsfw`, as the brief expected. xcards rows and all other themes were left alone.

### Apply results

| Check | Result |
|---|---|
| Validation (dry run on a copy, then real) | 0 errors. The scratch apply and the real apply gave identical counts |
| Packs written | **660** across 41 slots |
| Pieces | **27,490 in → 27,320 out.** Exact repeats inside a pack were removed. 27,490 = 27,708 (3.0 dry run) − 218 (the two newly skipped files) |
| Missing-piece check (built in) | passed: every kept piece is present |
| `categories/` unchanged | SHA-256 over every file, sorted: `77c9647a…69d9` before and after. `git status modular_builder/categories` is empty |
| `--force` | not used. Nothing was deleted that the table didn't produce |
| Recovered first pieces | 108 kept files have no header (the other 14 of the 122 recovered pieces are in skipped or duplicate files). **6/6 spot-checks found the first piece in its pack**: `makeup/closeups`, `surface/retroglitch`, `palette/abstract.glitchpastel`, `palette/abstract.contemporary`, `makeup/courtesan`, `outfit/ultra.main` |

### Pack counts per theme after the merges

abstract 15, closeups 11, courtesan 17, cyberpunk 2, default 1, fantasy 4, generic 13, goth 9, hdgraphics 3,
horror 1, miami 12, motel 7, nova 16, positive 1, punk 6, retroglitch 6, scifi 1, spacetime 11, ultra 5,
vintage 25, xcards 494. That is 21 theme buttons, down from 31.

### Browser re-check on the real packs

| Check | Result |
|---|---|
| Load | `/api/packs` returns 660 packs (1.8 MB) in about 90 ms. The page is ready in about 150 ms, with no slowness |
| Theme filter | nova → ★ counts drop to nova + generic packs. Optgroups show only those themes |
| Tag filter | nsfw "hide" removes nsfw packs from every ★ pool |
| ★ all packs + lock + Shuffle all | the locked row kept its piece. Other rows re-rolled. Empty slots show "(nothing to pick)" and are left out of the prompt |
| Recipe save/reload | Save as → reload restored the recipe, filter, lock, pieces and prompt exactly. The test recipe was deleted afterwards |
| UI problem found | **Pieces drawn before a filter change stayed in the prompt**, e.g. an nsfw pose with nsfw hidden. The reviewer rated it minor; it is now fixed (section D, M2) |

### Commits

- `06f0fba`: `decide` step and decisions CSV.
- **`d0dc9f4`: `packs/` + updated `pack_review.csv`** (661 files, one commit).

## C. Real batch

| Item | Result |
|---|---|
| File | `D:\sdxl_collection\sdxl_prompts_modular_prompts\mpb3_test_batch.txt`, a **new** file. The name was confirmed free first, and the folder's other 48 files were not touched |
| How | The page's own **Save batch**: count 10, mode overwrite on a file that didn't exist yet, filter All. The page reported "✓ 10 written" |
| Content | 3,148 bytes, **10 lines, one prompt per line, 0 blank lines, UTF-8 without BOM, LF line endings, no line break inside a prompt**, final newline present |
| Node check | **Pending user check.** Point a "Text Load Line From File" node at the file and confirm it reads line 1 and a random line |

## D. Final review

A fresh reviewer that had not seen the build read the code-only diff `b118288..d0dc9f4`, the spec, the plan
and this brief. It checked the five Review Focus items and probed the server. Verdict: "Ready to merge — with
fixes."

| # | Finding | Grade | Outcome |
|---|---|---|---|
| I1 | When every slot is empty, Save batch **emptied the ComfyUI file** and reported success | Important | **Fixed.** The server returns 400 "nothing to write" and leaves the file untouched. Test `test_save_batch_with_no_lines_refuses_and_keeps_file` |
| I2 | File errors (locked or read-only file, a folder named `.txt`, a corrupt recipe, a bad Content-Length) dropped the connection: "Failed to fetch". The `_last` autosave was not atomic | Important | **Fixed.** They now return a JSON 500/400 with the reason, and recipes are written to a temp file and swapped in. Tests: `…os_error_returns_json_500`, `test_corrupt_recipe_returns_json_500`, `test_recipe_put_leaves_no_temp_files` |
| I3 | Reopening a recipe whose pinned pack was deleted still showed the old piece, and put it into batches when locked (Review Focus #4) | Important | **Fixed.** The new `restorePiece` drops the piece when the pack is gone. JS test "restorePiece drops a saved piece whose pack is gone" |
| M1 | `apply` deleted `packs/` before writing, so a missing source or a lost piece left it half-built | Minor, cheap | **Fixed.** Sources are checked in validation, and the build goes into `packs.building/`, swapped in at the end. Tests `test_apply_missing_source_…`, `test_apply_failure_midway_…` (both fail on the old code) |
| M2 | A filter change left hidden pieces in the prompt and in Copy | Minor, cheap | **Fixed.** `staleSlots` re-rolls unlocked ★ rows whose piece the filter now hides. Lock still wins. JS test "staleSlots finds…" |
| M3 | Host header not checked: DNS rebinding could *read* packs and recipes (writes were already refused) | Minor | Listed in ROADMAP |
| M4 | A recipe named `_last` is accepted, then hidden and overwritten | Minor | Listed in ROADMAP |
| M5 | Outer quotes stripped from `"neon" sign and "rain"` (no real pack has this) | Minor | Listed in ROADMAP |
| M6 | `decide` missing from the docs; `--merge` without `=` gives a traceback; `apply` prints only totals | Minor | Docs **fixed**; the rest listed in ROADMAP |
| M7 | `/` shows a folder listing instead of the v3 page | Minor | Listed in ROADMAP |

**Declined** (the reviewer set these aside; I agree):
- "only <tag>" also hides `generic`/`base` packs (an explicit user choice, per the Task 5 ruling)
- save-batch may write any absolute `.txt` (that is the designed workflow, and only the page's own origin can
  call it)
- Excel may turn a variant like "1-2" into a date (validation then fails loudly)
- no concurrent-user handling (single-user local tool)

**Calls I made (cost if wrong):**
1. The fixes are folded into the unreleased 3.0 changelog entry; there is no 3.0.1 bump, because 3.0 has never
   shipped to `main` (cosmetic).
2. The empty-batch guard is enforced on the server only. The page shows the server's message rather than
   checking first (none; one round trip).

**Fix commits:** `96c33fc` (code + tests), `c116cda` (TECHNICAL, CHANGELOG, ROADMAP, docstring).

**Final tests:**
- New test files: 87 passed (`test_packlib`, `test_organize_packs` 51, `test_builder_server` 27,
  `test_builder_core_js` with 15 Node tests).
- Full suite: **487 passed, 2 skipped, 0 failed** (163 s).

## E. Decisions for the planner

### 1. Slot overlap

Rows only appear for slots that are in the recipe, so overlap mostly clutters the "+ slot" list (41 entries)
and splits pools: a ★ row draws from one slot only.

| Group | Packs (own) · pieces | Samples | Suggested |
|---|---|---|---|
| `fx` / `visualfx` | fx 3 (3) · 35 — visualfx 10 (6) · 213 | fx: "recursive trails bending chromatic wind" · visualfx: "Pixel crawl shimmer along high contrast edges", "Noise reduction waxy skin uncanny smoothness" | **Merge fx → visualfx.** Same kind of pieces; fx is only 3 retroglitch packs. No name clashes |
| `mood` / `vibe` / `atmosphere` | mood 2 (1) · 46 — vibe 2 (2) · 65 — atmosphere 1 (1) · 20 | mood: "the world smells of oil, rust, and adrenaline" · vibe: "storm watching solitude with tempest meditation" · atmosphere: "heat shimmer warping distant ridge", "rain curtain veiling the background" | **Merge vibe → mood** (both emotional tone; no clashes). **Keep atmosphere**: it describes physical air, haze and weather |
| `hair` / `makeup` / `hairmakeup` | hair 20 (7) · 597 — makeup 65 (5) · 1,165 — hairmakeup 9 (9) · 250 | hair: "two-tone hair" · makeup: "dark lips" · hairmakeup: "punk spikes tipped in chrome spray paint", "minimal makeup except stark kohl-rimmed eyes" | **Keep all three.** hairmakeup pieces combine both, so they would double up if mixed into hair or makeup. A recipe uses either hair + makeup or hairmakeup |
| `scene` / `setting` / `background` | scene 6 (6) · 106 — setting 83 (11) · 4,635 — background 2 (1) · 27 | scene: "Convenience store aisle empty at midnight" · setting: "elegant chair with a carved wood frame" · background: "Neon bokeh dots pink and teal city glow" | **Merge scene → setting** (both are places). One clash: `nova.og` exists in both and would become `setting/nova.og-scene`. **Keep background**: these are bokeh and backdrop pieces for portraits |
| `texture` / `surface` / `markmaking` | texture 5 (3) · 138 — surface 2 (2) · 40 — markmaking 3 (3) · 65 | texture: "latex finish with high gloss editorial bite" · surface: "holographic foil distress catching spectral light" · markmaking: "knife tip scoring into wet paint" | **Merge surface → texture** (finishes and materials; no clashes). **Keep markmaking** (the planner just chose it for printmaking marks) |

Reply format (mechanical): one line per merge, `old_slot,new_slot`. Leave out lines for groups you keep as
they are.

```
old_slot,new_slot
fx,visualfx
vibe,mood
scene,setting
surface,texture
```

Applying it needs a small `--merge-slot OLD=NEW` addition to `decide`, using the same clash rule. The task says
not to merge or rename slots in this phase, so it is not built yet. It would be the next task, with a re-apply
and a commit of `packs/`.

### 2. Merge authorization

**The branch is ready to merge to `main` and push**, with one soft item outstanding: the user's ComfyUI node
check of `mpb3_test_batch.txt`. Nothing in the code blocks the merge: the important review findings are
fixed, the suite is green, and the legacy page and `categories/` are unchanged.

Simplest path: the user confirms that the node reads the file, then authorizes "merge to main and push". The
user runs the main checkout, so the new page and `packs/` are invisible until then.

## F. Recommendation

**Authorize the merge once the node check passes.** Then use 3.0 for real for a while before deciding the slot
merges in E1, which can be a small follow-up task. Retiring the legacy page and `categories/` stays a ROADMAP
item for after real use. The minor review items (M3–M7) are recorded in ROADMAP. None of them affects daily
use.

**Stop here pending authorization.** Not done: merge to `main`, push, slot merges, any roadmap item.

## Evidence

- **Branch and commits:** branch `worktree-modular-builder-v2` (worktree `.claude\worktrees\modular-builder-v2`).
  Commits this phase: `06f0fba`, `d0dc9f4`, `96c33fc`, `c116cda`, and this report.
- **Decisions:** `modular_builder/tools/planner_decisions_3.0-apply.csv`. The updated table is
  `modular_builder/tools/pack_review.csv`.
- **Local only (git-ignored):** `.superpowers/sdd/2026-12-13-modular-builder-v2/`:
  - `apply-baseline-suite.log`, `final-suite.log`
  - `categories-before.sha`
  - `review-code-only.diff`
  - the ledger, `progress.md`
- **Test batch:** `D:\sdxl_collection\sdxl_prompts_modular_prompts\mpb3_test_batch.txt`.
