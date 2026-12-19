# Modular Prompt Builder 3.0 — Completion Report

Status: **Build complete and tested; one human decision outstanding.** The new page, pack format, cleanup
script and local server are finished on branch `worktree-modular-builder-v2` (repo 3.12.0, Builder 3.0.0). The
branch is not merged or pushed. The cleanup has **proposed** a layout for all 693 old piece files but has not
applied it. It is waiting on decisions for **53 files with no slot** (section C). Updated December 19, 2026.

## Background (for the planner)

The Modular Prompt Builder is a local browser page that builds random SDXL prompts from CSV "prompt piece"
files, one piece per line. It writes a batch `.txt` that a ComfyUI **"Text Load Line From File"** node reads
(step-through or random). Before this work:

- **Slow picking:** every slot's dropdown listed all 693 files.
- **Two naming schemes clashed:** `cat_outfit_goth` and `cat_novaskyrift_outfit_og`.
- **Fixed slots and order:** there were 10 slots, and the order was hard-coded.
- **Manual file handling:** batches downloaded to Downloads, and the user had to move and rename each one.

The user chose to keep the builder **standalone**, not part of the Sorter. Design:
`docs/superpowers/specs/2026-12-13-modular-builder-v2-design.md`. Plan:
`docs/superpowers/plans/2026-12-13-modular-builder-v2.md`.

## A. What was built

| Part | File(s) | Does |
|---|---|---|
| Pack format | `modular_builder/packlib.py` | Reads `packs/<slot>/<theme>[.<variant>].csv`. The `prompt_piece` header is optional, `# tags:` is an optional line, and cp1252/BOM/CRLF are tolerated. |
| Cleanup | `modular_builder/tools/organize_packs.py` | `propose` guesses slot/theme/variant/tags for every old CSV, marks duplicate and empty files as skip, renames clashes, and writes `tools/pack_review.csv`. `apply` validates that table, rebuilds `packs/`, refuses to delete hand-added packs without `--force`, and fails if any kept piece goes missing. |
| Server | `builder_server.py`, `start_server.py` | **Bound to 127.0.0.1** (it used to accept connections from other machines). API: `GET /api/packs`, `POST /api/save-batch` (absolute `.txt` path, folder must exist, overwrite or append), and recipe files `GET/PUT/DELETE /api/recipes/<name>`. Requests from another site are refused (403). |
| Page logic | `builder_core.js` | Theme/tag filter (`generic`/`base` always shown), **★ all packs** (a pack is picked first, then a piece), no repeats inside a pack until it is used up, prompt join in recipe order, batches with locks. |
| Page | `modular_builder_v2.html` | Layout "recipe strip + rows" as chosen from the mockups. You drag slot chips to reorder, add Free text and any slot, and use per-row pack select, 🎲 and 🔒, click-to-pick, Shuffle all, Copy, **Save batch straight to the ComfyUI file**, and named recipes. The page reopens where it was left. |
| Docs/release | README, GETTING_STARTED, TECHNICAL, CHANGELOG (3.0), VERSION.md (3.12.0), ROADMAP, `.gitignore` | The legacy page and `categories/` are untouched and marked legacy. |

Commits (oldest first): f59e96d spec · 6a06561 plan · d67c00d · e3bc4d2 · 5e692ba · b86fcf0 · ae0d715 ·
5fd23d5 · e5d246f review table · e45bdbd docs.

## B. Verification

| Check | Result |
|---|---|
| New unit tests | packlib 8, cleanup 42, server 23, page logic 13 (Node) — **all pass** |
| Full repo suite | 472 passed, 2 skipped. **2 failed + 2 errors**, all in `tests/test_crop_favorites.py` (Sorter, Tk "application has been destroyed"). That file passes 9/9 on its own, and the branch changes nothing under `sorter/`, so this was already there (tests leaking Tk state into each other). |
| Browser checklist (sample packs) | 8/8 pass: theme filter; hiding nsfw; real drag-reorder; lock + Shuffle all; batch 20 then append 5 = 25 lines to a path containing a space; save recipe + reload restores it; recipe pointing at a deleted pack shows "missing pack" and is skipped; a bad path shows the server's error. Free-text slot and piece picker also work. |
| Cleanup dry run on real data | 693 files, 28,608 pieces. 30 duplicate and 1 empty file skipped. **122 first pieces recovered** (123 files had no header and the old page dropped line 1; one of them was empty). A test apply into a scratch folder gave 662 packs and 27,708 → 27,538 pieces (exact repeats inside a pack removed), with nothing lost and `categories/` unchanged. |
| Not yet done | Real apply; a real batch into the user's ComfyUI prompt file (path not yet given); the final fresh-reviewer pass over the whole branch. |

**Correction:** the design doc first said 194 files lose their first piece. The real number is 123, because my
original shell check was wrong. The spec, changelog and docs are corrected.

### Calls Claude Code made during the build (cost if wrong)

1. The cleanup knows more slot words (`colors→palette`, `outfits→outfit`, `settings→setting`,
   `specialdetails→details`). xcards `Randomizer→action`, `BDSM/Loc→setting`, `BDSM/Outfit→outfit`, and other
   unmapped xcards files take a slot word from their name. This cut "needs slot" from 104 to 53 (low: every row
   is reviewable).
2. xcards variants drop words that repeat the folder name, e.g. `piercing-placement-nipple` instead of
   `piercing-placement-cat-piercing-placemen-2` (cosmetic).
3. On a name clash the cleanup tries the tag word first (`accessories/space.nsfw`) before `-2` (cosmetic).
4. Empty files are proposed as `skip`.
5. Save-batch turns line breaks inside a prompt into spaces and drops blank lines, so ComfyUI still reads one
   prompt per line (minor).
6. "Hide tag" also hides `generic`/`base` packs carrying that tag; always-shown only bypasses the theme filter
   (minor).
7. Every slot's current piece is saved into the recipe, so a reload restores the exact prompt (none).
8. Tag chips cycle *off → only → hide*; recipe names are asked with the browser's prompt box (cosmetic).

## C. Decision needed — pack review (53 files with no slot)

609 of the 662 kept files have a sensible guess already. The 53 below need a slot. Each has a suggestion. For
the rules, existing slots and the reply format, see section E.

### My own files (theme already set)
| file | n | theme / variant | samples | suggested |
|---|---|---|---|---|
| cat_abstract_horizon_treatments | 20 | abstract / horizon-treatments | razor-thin horizon separating two fields; soft lost-and-found edge; stepped terraces creating tiered horizon | **composition** |
| cat_abstract_printmaking_effects | 25 | abstract / printmaking-effects | linocut carve marks; woodcut grain chatter in sky; drypoint burr shadow lines | **texture** |
| cat_closeups_setups | 5 | closeups / setups | "1girl, solo, beauty, portrait, close up, editorial"; "1girl, solo, neon, vintage, close up, portrait" | **base** |
| cat_courtesan_horror_FXdistortion | 20 | courtesan / horror-fxdistortion | DV camcorder grain; interlaced scanlines; MPEG compression blocks | **visualfx** |
| cat_vintage_fashion_film | 20 | vintage / fashion-film | E-6 slide film; Kodachrome look; Ektachrome look | **medium** |
| cat_vintage_fashion_scans_magazine | 20 | vintage / fashion-scans-magazine | contact sheet borders; dust specks on negative scan; hairline scratches | **texture** |

### xcards "Modifiers" files (theme `xcards`; the variant is the folder plus the name)
| file (under xcards_aio_categories/Modifiers/) | n | samples | suggested |
|---|---|---|---|
| Fantasy/angle | 8 | dynamic wide view; cinematic establishing shot | **camera** |
| Fantasy/artist | 66 | Alan Lee; Alexander Jansson | **artreference** |
| Fantasy/effects | 10 | magical light; arcane lighting; ethereal glow | **visualfx** |
| Fantasy/qtype | 5 | (masterpiece, best quality…:1.4), (epic fantasy art…) | **quality** |
| Fantasy/styles | 8 | high fantasy; dark fantasy; sword and sorcery | **style** |
| Halloween/directors | 22 | style by Tim Burton; style by Guillermo del Toro | **artreference** |
| Halloween/effects | 23 | vignetting; film grain; chromatic aberration | **visualfx** |
| Halloween/qtype | 6 | (masterpiece…), (Halloween theme…) | **quality** |
| Halloween/visuals | 27 | eerie moonlight; flickering candlelight; jack-o'-lantern glow | **lighting** |
| Helpers/angle | 49 | low angle from below, dramatic upward tilt… | **camera** |
| Helpers/artist | 144 | art by Luis Royo; art by Frank Frazetta | **artreference** |
| Helpers/artsy | 56 | Abstract Expressionism art…; Dreamscape, Surreal… | **style** |
| Helpers/begin | 12 | masterpiece, best quality, very aesthetic… | **quality** |
| Helpers/dark | 20 | Dystopian style…; Dark Fantasy Art… | **style** |
| Helpers/end | 51 | (raw photo), (realistic textures:1.16)…; masterpiece, ultra detailed… | **quality** |
| Helpers/future | 27 | Biomechanical style…; Cybernetic style… | **style** |
| Helpers/photo | 72 | Analog film photo…; Cinematic film still… | **style** |
| ProPhoto/aperture | 10 | ƒ/1; ƒ/1.4; ƒ/2 | **lens** |
| ProPhoto/artistprompt | 30 | low-key lighting…, photography style of Hans Finsler | **artreference** |
| ProPhoto/artists | 223 | photography style of Aart Klein… | **artreference** |
| ProPhoto/filmcolor | 7 | color grading; sepia tone; faded colors | **palette** |
| ProPhoto/iso | 13 | ISO 100; ISO 200 | **camera** |
| ProPhoto/lensfocus | 13 | 4mm–14mm focal length; Fisheye focal length | **lens** |
| ProPhoto/negeffects | 32 | jpeg artifact; image compression; distorted | **skip** (negative-prompt terms) |
| ProPhoto/phototerms | 37 | asymmetry; balance; bokeh | **composition** |
| ProPhoto/poses | 29 | camera close-up on face; …kneeling | **pose** |
| ProPhoto/series | 93 | Canon EOS Rebel T7; Sony a7 IV | **camera** |
| ProPhoto/technique | 33 | backlighting; blending; bloom | **visualfx** |
| SciFi/angle | 8 | cinematic POV-shot; futuristic drone view | **camera** |
| SciFi/artists | 15 | by H.R. Giger; by Syd Mead | **artreference** |
| SciFi/cyberall | 30 | streaming set stage lights cyber loft… | **setting** |
| SciFi/cyberbackdrop | 7 | digital neon lights; gaming setup | **background** |
| SciFi/cyberlights | 5 | digital neon lights; stage lights | **lighting** |
| SciFi/cyberloft | 6 | cyber loft; futuristic apartment | **setting** |
| SciFi/cybermetal | 20 | massive outdoor festival main stage… | **setting** |
| SciFi/cyberscape | 13 | neon city; futuristic cityscape | **setting** |
| SciFi/cyberspace | 7 | digital pod; gaming zone | **setting** |
| SciFi/cyberstudio | 17 | cyber arena; holographic arena | **setting** |
| SciFi/genre | 39 | cyberpunk; Biopunk; Dieselpunk | **style** |
| SciFi/qtype | 5 | (masterpiece…), (sci-fi aesthetic…) | **quality** |
| Terms/creative | 186 | aesthetic exploration; artistic appreciation | **skip** (too vague to help a prompt) |
| Terms/grungy | 69 | antiquated; battered; beat up | **texture** |
| Vintage/artist | 10 | Henri Cartier-Bresson; Ansel Adams | **artreference** |
| Vintage/film | 9 | film grain; subtle scratches | **texture** |
| Vintage/lighteffect | 6 | light leak; vignetting | **visualfx** |
| Vintage/retrolook | 12 | 1950s aesthetic; film noir; daguerreotype | **style** |
| Vintage/weighted | 7 | (masterpiece…:1.4); (vintage photograph…:1.3) | **quality** |

### Two smaller checks

**Theme families.** These are the themes outside xcards, with how many packs each has:
abstract 9, biomechanicalscape 1, closeups 11, courtesan 17, cyber 1, cyberpunk 1, default 1,
earthsynthetic 1, fantasy 4, generic 13, geologicdreams 1, glitchpastel 1, goth 9, hdgraphics 3, horror 1,
miami 12, motel 7, nova 16, positive 1, psychogeography 1, punk 6, retrofuture 1, retroglitch 6, scifi 1,
space 2, spacetime 7, time 2, ultra 4, ultra1 1, vintage 25.

Some families are already folded together: `novaskyrift`/`obsidian` became **nova**, and `vintage_70s`/
`vintage_fashion` became **vintage** with the rest as the variant. Are there obvious merges that would make
the theme buttons more useful? Candidates I see: ultra + ultra1; cyber + cyberpunk; space + time → spacetime.
The many one-pack themes (biomechanicalscape, geologicdreams, psychogeography, retrofuture, earthsynthetic,
glitchpastel) could go under one theme, such as `abstract`, with their old name as the variant.

**Renamed to avoid a clash** (fine as they are unless you see a better grouping):
accessories/space.nsfw, accessories/time.nsfw, bodytype/generic.pg13, bodytype/generic.full,
camera/closeups.2, outfit/goth.nsfw, setting/miami.2, outfit/generic.nsfw.

## D. Recommendation

**Ready to apply and ship once section C is answered.** The remaining steps are mechanical:

1. Apply the planner's decisions to `pack_review.csv`, run `organize_packs.py apply`, and commit `packs/`.
2. Save a real batch to the user's ComfyUI prompt `.txt` (**the user needs to give the path**) and confirm the
   node reads it.
3. Run the final whole-branch review with a fresh reviewer, fix anything important with tests first, and
   re-run the suite.
4. Ask the user before merging to `main` and pushing. The user runs code from the main checkout, so the new
   page is invisible until then.

Not started, and kept out of scope: retiring the legacy page and `categories/` (a ROADMAP item for after
real use), per-piece weights, sending prompts to ComfyUI's API, and any Sorter integration. **Stop here
pending the planner's answers to section C.**

## E. Reference for the planner

### Rules

- **Slots** are folder names: lower-case letters, digits and `-` only. These already exist:
  `accessories, action, age, artreference, atmosphere, background, base, bodytype, camera, composition,
  details, emotion, expression, eyes, footwear, fx, hair, hairmakeup, jewelry, lens, lighting, makeup,
  markmaking, medium, mood, motif, outfit, palette, pose, quality, race, scene, setting, skin, style, subject,
  surface, texture, vibe, visualfx, weapon`. A new slot is allowed, but reuse an existing one when it fits,
  because every slot becomes a row in the page.
- **Theme** is the part of the filename before the first `.`, and the theme buttons filter on it. **Variant**
  is the rest. Both use the same character rules, and the variant may be empty.
- **Action** is one of:
  - `keep`: becomes a pack
  - `skip`: dropped from the packs; the old file stays in `categories/`
  - `merge`: adds its pieces to the `keep` row with the same slot, theme and variant
- No two `keep` rows may share the same slot + theme + variant.
- All files from the third-party "xcards" collection have theme `xcards` and tag `xcards`, so one click can
  hide them.

### Reply format

1. For the 53 files, say **"suggestions OK"**, or list only the ones you'd change.
2. Your theme-merge recommendations, if any, as `old theme → new theme (variant)`.
3. Please return every change in this exact CSV form, as part of the next task for Claude Code, so it can be
   applied mechanically:

```
source,slot,theme,variant,tags,action
cat_closeups_setups.csv,base,closeups,setups,,keep
xcards_aio_categories/Modifiers/ProPhoto/cat_prophoto_negeffects.csv,,xcards,modifiers-prophoto-negeffects,xcards,skip
```

`source` is the file path relative to `categories/`, exactly as above: own files are `cat_<name>.csv`, and
xcards files are `xcards_aio_categories/Modifiers/<Folder>/cat_<folder>_<name>.csv`. Leave `tags` empty to keep
the current tags.

## Evidence

The branch is `worktree-modular-builder-v2`, in the worktree `.claude\worktrees\modular-builder-v2`. The review
table is `modular_builder/tools/pack_review.csv` (one row per old file). The build ledger with every ruling and
test run is `.superpowers/sdd/2026-12-13-modular-builder-v2/progress.md`, kept local and git-ignored.
