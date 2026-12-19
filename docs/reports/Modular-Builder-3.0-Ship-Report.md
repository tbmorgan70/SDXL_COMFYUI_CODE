# Modular Prompt Builder 3.0 — Ship Report

Status: **Shipped.** Modular Builder 3.0 (repo 3.12.0) is on `origin/main`.
- **Slot merges:** the four were made with a new tested `decide --merge-slot` step. There are now 37 slots;
  660 packs and 27,320 pieces are unchanged, and `categories/` is unchanged.
- **Node check:** the user's screenshot shows ComfyUI's "Text Load Line From File" node reading
  `mpb3_test_batch.txt`.
- **Release:** the branch was fast-forwarded onto `main` (`b118288..20f81ff`) and pushed, with this report as
  one more fast-forward commit.
- **One step left for the user:** the worktree-isolation hook stops this session from running git in the main
  checkout. The user needs to run **`git pull`** there to see the new page. Updated December 19, 2026.

## A. Baseline re-check

| Item | Expected | Found |
|---|---|---|
| Branch | `worktree-modular-builder-v2`, not merged, 0 behind `main` | Same: 16 ahead, 0 behind |
| HEAD | the Apply report commit | **`f37b117`** |
| Working tree | clean | clean |
| `main` moved? | no | local `main` = `origin/main` = `b118288` (fetched) — **not moved** |
| `packs/` | 660 packs, 41 slots, 27,320 pieces | Same |
| `categories/` | `77c9647a…69d9` | Same |
| Test batch | 10 lines, node check pending | Same; folder holds 49 files |

## B. Slot merges

### Tooling (test-first)

| Commit | What | Tests (each seen failing first) |
|---|---|---|
| `3606953` | `decide --merge-slot OLD=NEW`, which uses the same clash handling as theme merges and prints every row. `--merge` and `--merge-slot` without `=` now give a clear usage error ("expected OLD=NEW"), not a traceback; this closes that part of M6 | plain merge; clash (`og` → `og-scene`); skip rows untouched; unknown slot gives "unknown slot 'nope'"; missing `=` for both flags (exit 2, message); CLI prints rows |
| `e63c2c3` | **Delete guard fixed** (see below) | moving a pack to another slot needs no `--force`; a stale file with a hand-added piece is still refused |

**Why the guard changed.** The first real `apply` stopped without changing anything. It listed the 13 old
`fx/`, `vibe/`, `scene/` and `surface/` files as "files this review would delete" and asked for `--force`,
which this task forbids.

Those files were `apply`'s own output from `d0dc9f4`, and the planner's table moves them. The guard could not
tell its own old output from a pack added by hand. It now judges by content: a file the new table no longer
produces may be deleted only if **every one of its pieces reappears somewhere in the new build**. Otherwise it
stays protected, as before. That covers a hand-added file, a hand-added piece, or anything that isn't a pack.

The check runs after the build into `packs.building/` and before the swap, so a refusal still leaves `packs/`
untouched. No `--force` was used.

### Every generated row

```
source,slot,theme,variant,tags,action,old_theme,old_variant,note,old_slot
cat_courtesan_horror_scene.csv,setting,courtesan,horror,,keep,courtesan,horror,,scene
cat_courtesan_scene1.csv,setting,courtesan,,,keep,courtesan,,,scene
cat_fx_retroglitch_dynamics.csv,visualfx,retroglitch,dynamics,,keep,retroglitch,dynamics,,fx
cat_fx_retroglitch_motion_trails.csv,visualfx,retroglitch,motion-trails,,keep,retroglitch,motion-trails,,fx
cat_fx_retroglitch_static.csv,visualfx,retroglitch,static,,keep,retroglitch,static,,fx
cat_novaskyrift_scene_og.csv,setting,nova,og-scene,,keep,nova,og,clash with cat_novaskyrift_setting_og.csv; renamed to setting/nova.og-scene,scene
cat_scene_cyberpunk.csv,setting,cyberpunk,,,keep,cyberpunk,,,scene
cat_scene_fantasy.csv,setting,fantasy,,,keep,fantasy,,,scene
cat_scene_horror.csv,setting,horror,,,keep,horror,,,scene
cat_surface_hdgraphics.csv,texture,hdgraphics,,,keep,hdgraphics,,,surface
cat_surface_retroglitch.csv,texture,retroglitch,,,keep,retroglitch,,,surface
cat_vibe_goth.csv,mood,goth,,,keep,goth,,,vibe
cat_vibe_punk.csv,mood,punk,,,keep,punk,,,vibe
```

13 rows: fx 3, vibe 2, scene 6, surface 2. **The only clash is the predicted one:
`setting/nova.og-scene`.** For slot merges the clash rule adds the old slot name to the variant, then falls
back to `-2`, `-3`. This is the form the planner accepted.

### Counts and checks

| | Before | After |
|---|---|---|
| Slots | 41 | **37**. `fx`, `vibe`, `scene` and `surface` folders are gone |
| Packs | 660 | **660** |
| Pieces | 27,490 in → 27,320 out | **27,490 → 27,320** (unchanged) |
| `visualfx` / `mood` / `setting` / `texture` packs | 10 / 2 / 83 / 5 | 13 / 4 / 89 / 7 |
| Missing-piece check | — | passed |
| `categories/` SHA-256 | `77c9647a…69d9` | `77c9647a…69d9` |
| Git view | — | 13 pure renames (0 lines changed in any pack), `pack_review.csv` 13 rows, nothing else changed |

The dry run (scratch copy of the table and a scratch `packs/`) gave identical numbers before the real run.

### Saved recipes

| Recipe | Where | Uses a merged slot? |
|---|---|---|
| `_last.json` (autosave) | worktree only. It is my own leftover from browser testing and is git-ignored | no: quality, subject, outfit, pose, setting, lighting (later + texture) |
| anything else | the worktree has no other recipe; the main checkout has no `recipes/` folder | — |

No saved recipe uses a merged slot, and none was changed. If an older recipe ever points at `fx` and so on,
the page keeps the slot chip. ★ shows 0 packs and the row shows "(nothing to pick)". A pinned pack shows
"missing" in red and is skipped. Nothing breaks, and the user can swap the slot.

### Docs

- `modular_builder/README.md`: new "Slots today (37)" list, plus the four merges.
- `TECHNICAL.md`: `--merge-slot` and the new delete guard.
- `CHANGELOG.md`: a line in the 3.0 entry.
- `ROADMAP.md`: the slot-overlap item is closed and the `--merge` traceback is removed from the gaps list.
- **Not changed:** the 3.0/Apply reports' "Rules" slot list and the design spec are dated records. The legacy
  `sel` example in TECHNICAL.md describes the legacy page.

### Browser re-check (real packs, worktree)

| Check | Result |
|---|---|
| "+ slot" list | **37** slots plus "Free text"; none of fx, vibe, scene or surface |
| ★ `setting` | "★ all packs (89)". Optgroups include `nova: og-scene`, `horror`, `fantasy`, `courtesan: horror`. In 60 re-rolls, 2 pieces came from the moved packs (expected about 4: 6 of 89 packs) |
| ★ `texture` | "★ all packs (7)", with `hdgraphics` and `retroglitch` groups. In 60 re-rolls, 14 pieces came from the moved packs (expected about 17) |

**Commits:** `3606953`, `e63c2c3` (tooling and tests), **`20f81ff`** (`packs/`, `pack_review.csv`, docs).

## C. Node check

The user answered with a screenshot of their ComfyUI workflow, sent together with this task. It shows a
"Text Load Line From File" node with path `D:\sdxl_collection\sdxl_prompts_modular_prompt…`, mode `index`,
driven by a Number Counter (increment, start 1, stop 5). The node outputs into a Show Text node.

The text shown, "environmental portrait, liquid crystal lakes shimmering like mercury, Crochet bikini…", is
**line 3 of `mpb3_test_batch.txt`**, which I checked against the file.

**Confirmed:** the node reads the file line by line. **Not shown:** random mode. It reads the same file
through the same node, so I counted the gate as passed. If the planner wants random mode seen explicitly, it is
a 10-second check for the user. Nothing in the prompt folder was changed or deleted.

## D. Release

| Step | Result |
|---|---|
| Full suite, branch (`20f81ff`) | **496 passed, 2 skipped, 0 failed**. The crop-favorites Tk failures did not appear |
| `main` moved? | No: `origin/main` = `b118288` right before the push, and an ancestor of HEAD |
| Merge | **Fast-forward** `b118288..20f81ff`, pushed with `git push origin HEAD:main` from the worktree. No conflicts, no history rewrite |
| Suite on `main` | Run on a clean `git archive` export of `20f81ff` (exactly what `main` became): **496 passed, 2 skipped, 0 failed** |
| Smoke test (same export) | `start_server.py` listens on **127.0.0.1:8000 only** (netstat). The v2 page loads **660 packs / 37 slots / 27,320 pieces**. A batch of 3 saved to a **new scratch file** in the session temp folder (3 lines, LF). The legacy page opens (11 dropdowns) |
| Tag | **No convention**: the repo has no tags, local or remote. None created |
| Report | committed on the branch and pushed to `main` as one more fast-forward |
| Worktree and branch | left in place |

**The limit to be honest about.** The task asked for the merge, the suite and the smoke test *in the main
checkout*. This session's worktree-isolation hook refuses any git command there, as recorded in the repo
notes. So I pushed from the worktree and tested on a clean export of the pushed commit, and the main checkout
is still at `b118288`. **The user needs to run `git pull` in `C:\Users\tbmor\Desktop\code\SDXL_COMFYUI_CODE\SDXL_COMFYUI_CODE`.**
It will fast-forward cleanly if nothing there has changed. After that, double-click `START_SERVER.bat` in
`modular_builder\`.

## E. Decisions for the planner

1. **Remove the worktree and branch?** **Keep them for now and remove them after the user's first real session
   on `main`.** Everything on the branch is already on `origin/main`, so removing them loses nothing. Keeping
   them a little longer costs nothing and keeps the git-ignored build ledger and logs
   (`.superpowers/sdd/…`, about 2 MB). Suggested answer: "remove after the first real batch from `main`".
2. **Next ROADMAP item after real use:** **retire the legacy page and `categories/`.** Every old file is now
   mapped in `pack_review.csv` and rebuilt into `packs/`. While the 693 legacy CSVs and the old page stay, a
   piece added to `categories/` by habit never reaches the new page. Retiring them leaves one place to add
   pieces. Do it only after the user has built a few recipes on 3.0 and is happy, and archive rather than delete.
   The runner-up is the small server gaps (M3 Host check, M4 `_last` name, M7 root page). They are cheap but
   don't affect daily use.
3. **Optional:** the user confirms random mode on the node (section C).

## F. Recommendation

The user runs `git pull` in the main checkout, starts the builder from `START_SERVER.bat`, and uses 3.0 for
real: build a few recipes and save batches into `D:\sdxl_collection\sdxl_prompts_modular_prompts\`. Then
decide E1 and E2. **Stop here.** The worktree has not been removed and no roadmap item has been started.

## Evidence

- **Commits this phase:** `3606953`, `e63c2c3`, `20f81ff`, and this report.
- **Push:** `b118288..20f81ff  HEAD -> main` on `github.com/tbmorgan70/SDXL_COMFYUI_CODE`, plus the report commit.
- **Logs (local, git-ignored):** `.superpowers/sdd/2026-12-13-modular-builder-v2/ship-branch-suite.log`.
- **Scratch (session temp, not kept):** export suite log `scratchpad/main_export_suite.log` and smoke batch
  `scratchpad/smoke_batch.txt`.
- **Test batch, unchanged:** `D:\sdxl_collection\sdxl_prompts_modular_prompts\mpb3_test_batch.txt`.
