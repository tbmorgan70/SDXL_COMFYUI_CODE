# Changelog

## Version 3.0 - Packs & Recipes (December 13, 2026)

### New
- **New page `modular_builder_v2.html`** (the old page stays as the legacy page):
  - **Recipe strip:** drag slots into any order; quality tags, base prompt (Free text) and every slot can sit
    anywhere; add, remove or switch off slots; save and load recipes by name (`recipes/*.json`)
  - **Theme and tag filter** narrows every slot's pack list at once; `generic` / `base` packs always shown
  - **★ all packs** per slot: picks a pack, then a piece, so small packs get their share
  - Per-slot 🎲 re-roll, 🔒 lock, click-to-pick piece list
  - **Save batch straight to the `.txt` your ComfyUI node reads** (overwrite or append) — no download/rename
  - No repeated piece within a pack in a batch until the pack is used up
- **`packs/<slot>/<theme>[.<variant>].csv`** layout with optional `# tags:` line, built from `categories/` by
  `tools/organize_packs.py` (propose → review in Excel → apply)
- Server bound to 127.0.0.1 only, with a small JSON API (packs, save-batch, recipes)

### Fixed
- Files without a `prompt_piece` header no longer lose their first piece (123 legacy files did)
- Identical duplicate files (30) and an empty file dropped from the packs; misspelled names
  (`jewlery`, `hairakeup`, `pallette`, a space in a name) normalised
- `packs/` built from the reviewed table (December 19): 660 packs, 27,320 pieces; 53 slot-less files given a
  slot, two dropped (negative-prompt terms, vague terms), ten one-off themes folded into `abstract`,
  `spacetime`, `cyberpunk` and `ultra` (new `decide` step)
- From the final review: Save batch can no longer empty the prompt file when every slot is empty; file
  errors show their reason instead of "Failed to fetch"; recipes save atomically; a recipe whose pack was
  deleted no longer shows the old piece; changing the filter re-rolls rows whose piece it now hides;
  `apply` checks sources first and never leaves `packs/` half-built
- Four overlapping slots merged (December 19): `fx` → `visualfx`, `vibe` → `mood`, `scene` → `setting`,
  `surface` → `texture` — 37 slots (new `decide --merge-slot`); `apply` now deletes its own moved packs without
  `--force` and still protects any file whose pieces would be lost

## Version 2.0 - Fully Customizable Edition

### New Features
- ✨ **Customizable Base Prompt**: User input box for base prompt (replaces hardcoded "1girl, solo")
- ✨ **Customizable Quality Tags**: User input box for quality/style tags (replaces hardcoded quality string)
- 🎰 **Live Combinations Counter**: Real-time display of total possible prompt combinations
  - Updates when categories are toggled on/off
  - Updates when CSV files are loaded
  - Formatted with commas for readability (e.g., "1,234,567")
- 📋 **Enhanced UI**: Cleaner input controls with labels above the prompt output

### Improvements
- Removed duplicate quality tag checking logic (no longer needed)
- All input boxes trigger real-time updates
- Better visual hierarchy with input boxes before output
- Combinations counter styled to match the theme
- All 10 categories now support dynamic CSV loading

### Technical Changes
- Added `updateCombinationsCount()` function
- Updated `update()` function to read from input boxes
- Updated `generateBatchPrompts()` to use dynamic inputs
- Added `onchange` handlers to all category checkboxes
- Initialized counter on page load

### Bug Fixes
- Fixed prompt generation to properly use user-supplied values
- Improved real-time updates across all interactions

---

## Version 1.0 - Modular CSV System

### Initial Features
- 10 modular categories with individual controls
- CSV file loading system for dynamic content
- Lock system for randomization
- Batch prompt generation
- Copy to clipboard functionality
- Local server setup for file access
- Category enable/disable toggles
- Custom category naming
