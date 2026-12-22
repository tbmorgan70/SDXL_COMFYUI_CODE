# 📌 Version Information

**Last Updated:** December 22, 2026

---

## 🎯 Repository Version: 3.13.0

**Release Date:** December 22, 2026  
**Status:** ✅ Released  
**Codename:** "Sort by Tag"

### What's New in 3.13:
- ✅ **Sorter 3.11** — Sort by Tag: framing, pose, setting, hair color, medium, shape or size; pictures are tagged
  once, every folder is previewed before copying or moving, and weak matches go to Unsure (opens in Triage)
- ✅ The WD tagger uses the GPU when it runs on its own; failed copies and moves now log the real reason
- ✅ Design and plan: [docs/superpowers/specs/2026-12-22-sort-by-tag-design.md](docs/superpowers/specs/2026-12-22-sort-by-tag-design.md), [docs/superpowers/plans/2026-12-22-sort-by-tag.md](docs/superpowers/plans/2026-12-22-sort-by-tag.md)

### What Was New in 3.12:
- ✅ **Modular Builder 3.0** — new page with a draggable recipe order, theme/tag filter, ★ all-packs pools,
  locks, saved recipes, and **Save batch straight to the `.txt` ComfyUI reads**
- ✅ Prompt pieces reorganised into `modular_builder/packs/<slot>/<theme>[.<variant>].csv` by a reviewable
  cleanup script; 123 files no longer lose their first piece; duplicates dropped
- ✅ Design and plan: [docs/superpowers/specs/2026-12-13-modular-builder-v2-design.md](docs/superpowers/specs/2026-12-13-modular-builder-v2-design.md), [docs/superpowers/plans/2026-12-13-modular-builder-v2.md](docs/superpowers/plans/2026-12-13-modular-builder-v2.md)

### What Was New in 3.11:
- ✅ **Sorter 3.10** — Dataset Builder: folders → review grid (near-duplicate, small and watermark warnings, Manual Crop) → PromptGen captions with style words stripped and a trigger word → numbered image + `.txt` training folder
- ✅ Optional WD tagger and a per-dataset `style_rules.txt`
- ✅ Design and plan: [docs/superpowers/specs/2026-12-06-dataset-builder-design.md](docs/superpowers/specs/2026-12-06-dataset-builder-design.md), [docs/superpowers/plans/2026-12-06-dataset-builder.md](docs/superpowers/plans/2026-12-06-dataset-builder.md)

### What Was New in 3.10:
- ✅ **Sorter 3.9** — People mode for Sort by Color: skin is ignored, so photos of people sort by clothes and room instead of Brown (Brown 429 → 175 of 898 test photos)

### What Was New in 3.9:
- ✅ **Sorter 3.8** — Prompt Scrubber: Civitai Prep rewrites words Civitai flags, using your own `scrub_rules.txt`, and lists images with words that have no safe rewrite in `scrub_report.txt`
- ✅ Design and plan: [docs/superpowers/specs/2026-11-22-prompt-scrubber-design.md](docs/superpowers/specs/2026-11-22-prompt-scrubber-design.md)

### What Was New in 3.8:
- ✅ **Sorter 3.7** — Find Duplicates: identical copies and look-alikes across the folders you pick, highest-resolution copy kept, extras to a restorable trash
- ✅ Image index (SQLite, parallel scan, thumbnails) that the planned Source Finder will reuse
- ✅ Design and plan: [docs/superpowers/specs/2026-10-24-duplicate-finder-design.md](docs/superpowers/specs/2026-10-24-duplicate-finder-design.md)
- ✅ Since 3.8.0: Sorter 3.7.1 cleanup — Sort by Checkpoint no longer uses filename fragments, Extract face framing fixed, ten Manual Crop fixes, Find Duplicates polish; 3.7.2 comparison images by the checkpoint used; 3.7.3 Triage crop waits for a bucket, output folders for Manual Sort/Crop, starred crop sizes (see [sorter/CHANGELOG.md](sorter/CHANGELOG.md))

### What Was New in 3.7:
- ✅ **Sorter 3.6** — Manual Crop: a fixed frame at an exact preset size with the image floating underneath; press C in Triage or use the Manual Crop mode
- ✅ Resolution badge (native / AI-upscale / too soft) and AI upscale of just the cropped region when needed
- ✅ Crops are metadata-preserving copies in `cropped__<W>x<H>/` — originals are never touched
- ✅ Design and plan: [docs/superpowers/specs/2026-10-04-manual-crop-design.md](docs/superpowers/specs/2026-10-04-manual-crop-design.md)
- ✅ Since 3.7.0: Sorter 3.6.1 crop size keys and more portrait sizes, 3.6.2 custom-sampler (Krea2/Flux) tracing, 3.6.3 "ER SDE" sampler label

### What Was New in 3.6:
- ✅ **Sorter 3.5** — AI Upscale mode: the models already in ComfyUI's `upscale_models`, on the GPU, to a target long edge, preserving PNG metadata
- ✅ VRAM-aware tiling that avoids Windows' silent spill-to-system-RAM slowdown
- ✅ Extract can AI-upscale just the region around a face when the source is too small for the framing
- ✅ Plan and evaluation of nextgenUp / RAIV: [docs/UPSCALING_PLAN.md](docs/UPSCALING_PLAN.md)
- ✅ Also since 3.5: Sorter 3.4.1 self-describing output folders, 3.4.2 upscaler-as-checkpoint fix, 3.4.3 VAE attachment on Civitai + robust GUI launcher

### What Was New in 3.5:
- ✅ **Sorter 3.4** — PDF pages stored as tiled scan strips are reassembled automatically (no more half-page extractions)
- ✅ Face framing moved to named presets (Close-up → Wide)
- ✅ Extractor reports when a source lacks the resolution for the requested framing, with an opt-in upscaling override

### What Was New in 3.4:
- ✅ **Sorter 3.3** — face-centered crop works: YOLO backend (reuses your existing `face_yolov8m.pt`) with OpenCV Haar fallback
- ✅ Root-caused the mediapipe failure: 0.10.x removed the `mp.solutions` API entirely
- ✅ Face crops never upscale past native resolution; new Face zoom control

### What Was New in 3.3:
- ✅ **Sorter 3.2** — magic-byte archive detection: mislabeled `.cbr`/`.cbz` files now extract correctly
- ✅ New archive formats: CB7/CBT/ZIP/RAR/7Z/TAR, with RAR backend auto-detection (7-Zip, PeaZip, WinRAR, NanaZip)
- ✅ Civitai Prep can run automatically as part of any sort operation

### What Was New in 3.2:
- ✅ **Sorter 3.1** — Civitai Prep: embed Model/LoRA/VAE/embedding hashes + Civitai resource IDs into PNGs so uploads auto-detect every resource
- ✅ Link-aware workflow metadata tracing (`WorkflowTrace`) — fixes refiner prompts and raw node-links in .txt reports
- ✅ Runtime prompt merging (Florence2 captions + template text)

### What's New in 3.1:
- ✅ **Sorter 3.0 released** — Extract Images, Manual Sort (Triage), and rewritten Color engine
- ✅ Extract Images: PDF/EPUB/MOBI/CBR/CBZ extraction with auto-crop presets + face-centered crop
- ✅ Manual Sort: keyboard-driven visual triage into custom-named buckets
- ✅ Color sorting: HSV pixel voting with chromatic priority and intuitive tuning sliders
- ✅ Standalone `ImageExtractor/` deprecated (superseded by Sorter's Extract Images mode)
- ✅ `civitai_converter/` removed from repository
- ✅ Version numbers unified across code and documentation

### What Was New in 3.0:
- ✅ Complete knowledge preservation system (Phase 1)
- ✅ Resolved duplicate nested structures (Phase 1)
- ✅ Consolidated documentation (Phase 1)
- ✅ Unified Git workflow guide (Phase 1)
- ✅ Technical documentation hub created (Phase 2)
- ✅ Archive reorganization complete (Phase 2)
- ✅ Comprehensive documentation cross-linking (Phase 2)
- ✅ Tool-specific documentation enhancement (Phase 3)
- ✅ Builder catalog created (Phase 3)
- ✅ All tool READMEs enhanced with cross-references (Phase 3)
- ✅ Integration planning complete (Phase 4)
- ✅ Unified architecture designed (Phase 4)
- ✅ Testing strategy established (Phase 4)
- ✅ Quality assurance complete (Phase 5)
- ✅ Documentation validated (100+ links, 42 files)
- ✅ Repository audited and cleaned
- ✅ Quick start instructions verified
- ✅ Installation procedures validated

---

## 🛠️ Component Versions

### Main Sorter - **v3.11.0** ✅ Production Ready
**Location:** `sorter/`  
**Status:** Active Development  
**Last Updated:** December 22, 2026

#### Features:
- Sort by Base Checkpoint (SDXL, Pony, etc.)
- Sort by LoRA Stack (v2.3+)
- Generate Metadata Only mode (v2.3+)
- Auto-Open Output Folder (v2.3+)
- Automatic Metadata Preservation (v2.4+)
- Extract Images from PDF/EPUB/MOBI/CBR/CBZ with auto-crop + face crop (v3.0)
- Manual Sort — visual triage with custom buckets (v3.0)
- Color sorting via HSV pixel voting with tuning sliders (v3.0)
- Civitai Prep — resource hashes for auto-detection on upload (v3.1)
- AI Upscale with ComfyUI upscale models (v3.5)
- Manual Crop at exact preset sizes (v3.6)
- Dataset Builder — review grid, captions, LoRA training folder (v3.10)
- Sort by Tag — framing, pose, setting, hair color, medium, shape, size, previewed first (v3.11)
- Search & Sort by Metadata
- Both GUI and CLI interfaces

#### Recent Changes:
- **v3.11:** Sort by Tag; WD tagger on the GPU by itself; failed copies log the real reason
- **v3.10:** Dataset Builder
- **v3.6.x:** Manual Crop (fixed frame, metadata-preserving copies, AI upscale of the region); Tab/O size keys; custom-sampler workflow tracing; "ER SDE" sampler label
- **v3.5:** AI Upscale mode (ComfyUI models via spandrel, VRAM-aware tiling); Extract AI-upscales too-small crops
- **v3.4.x:** Self-describing output folders; upscaler-as-checkpoint fix; VAE attachment on Civitai; robust launcher
- **v3.4:** PDF page auto-stitching; named face framing presets; framing-limit reporting
- **v3.3:** YOLO-backed face crop with Haar fallback; no-upscale framing; Face zoom control
- **v3.2:** Universal archive support (magic-byte detection, CB7/CBT/ZIP/RAR/7Z/TAR); Civitai Prep chained to any sort
- **v3.1:** Civitai Prep — resource hash embedding for auto-detection on upload; link-aware metadata tracing
- **v3.0:** Extract Images mode, Manual Sort (Triage) mode, color engine rewrite
- **v2.4:** Automatic metadata preservation - PNG images move with their .txt files
- **v2.3:** LoRA Stack sorting, Metadata-only mode, Auto-open output
- **v2.0:** Production-ready release from consolidated repo

**Documentation:**
- [sorter/README.md](sorter/README.md)
- [sorter/CHANGELOG.md](sorter/CHANGELOG.md)
- [sorter/FEATURE_SHOWCASE.md](sorter/FEATURE_SHOWCASE.md)

---

### CivitAI Converter - 🗑️ Removed
**Status:** Removed from repository (2026)  
Old versions remain available in git history if ever needed.

---

### Image Extractor - 📦 Deprecated
**Location:** `ImageExtractor/`  
**Status:** Superseded by Sorter 3.0's built-in **Extract Images** mode  
Kept for reference only; will not receive further updates.

---

### Builder Suite - **v1.5.0** ✅ Available
**Location:** `builder/`  
**Status:** Active Collection  
**Last Updated:** Ongoing additions

#### Features:
- Dynamic prompt generation interfaces
- Interactive HTML dashboards
- Custom workflow builders
- 15+ themed builder templates

#### Templates Include:
- Ultra Disco Dollz
- Ultra Nova Skyrift
- Ultra Retro Sci-Fi
- Generic Dual-Toggle
- Pink Gunz Anime
- And many more...

**Documentation:**
- [builder/README.md](builder/README.md)
- [builder/usage_guide.md](builder/usage_guide.md)
- [builder/technical_reference.md](builder/technical_reference.md)

---

### Modular Builder - **v3.0.0** ✅ Active
**Location:** `modular_builder/`  
**Status:** Active Development  
**Last Updated:** December 13, 2026

#### Features:
- v3 page (`modular_builder_v2.html`): recipe order you drag, theme/tag filter, ★ pools, locks, saved recipes
- Save batch straight to the ComfyUI prompt `.txt` (overwrite or append)
- Packs: `packs/<slot>/<theme>[.<variant>].csv`, built from `categories/` by `tools/organize_packs.py`
- Legacy page (`modular_prompt_builder.html`) and `categories/` kept until v3 is proven

#### Recent Changes:
- **December 2026 (3.0):** Packs & Recipes — see `modular_builder/CHANGELOG.md`
- **March 2026:** Resolved duplicate nested structure
- Preserved unique Nova Skyrift HTML
- Consolidated vintage categories

**Documentation:**
- [modular_builder/README.md](modular_builder/README.md)
- [modular_builder/GETTING_STARTED.md](modular_builder/GETTING_STARTED.md)
- [modular_builder/TECHNICAL.md](modular_builder/TECHNICAL.md)

---

### Legacy Unified Sorter - **v1.0.0** 📦 Archived
**Location:** `unified_sorter.py` (root)  
**Status:** Legacy Reference  
**Last Updated:** Pre-consolidation

#### Features:
- Original multi-mode sorter
- Text file organization
- ComfyUI batch processing
- Color analysis features

**Superseded By:** Sorter v3.0 (in `sorter/` directory)

---

## 📊 Version History

### v3.1.0 - July 12, 2026 - "Sorter 3.0" ✅ Released
**Focus:** Major Sorter feature expansion and documentation unification

**Highlights:**
- ✅ Sorter 3.0: Extract Images mode (PDF/EPUB/MOBI/CBR/CBZ → images, crop presets, face crop)
- ✅ Sorter 3.0: Manual Sort (Triage) — visual gallery with keyboard bucket assignment
- ✅ Sorter 3.0: Color engine rewrite (HSV pixel voting, chromatic priority, tuning sliders)
- ✅ Deprecated standalone ImageExtractor; removed civitai_converter
- ✅ Unified version numbers across code and docs

### v3.0.0 - March 2026 - "Unified Overhaul" ✅ Complete
**Focus:** Knowledge preservation, cleanup, and organization

**Phase 1 Complete (March 1, 2026):**
- ✅ Created knowledge management system (KNOWLEDGE_INDEX, CONVERSATION_LOG, CURATION_PLAN)
- ✅ Moved recovered knowledge into repository
- ✅ Resolved duplicate modular_builder/modular_builder/ structure
- ✅ Consolidated git documentation → GIT_WORKFLOW.md
- ✅ Created comprehensive VERSION.md (this file)
- ✅ Archived outdated documentation
- ✅ Standardized version numbers

**Phase 2 Complete (March 6, 2026):**
- ✅ Created docs/ directory with technical documentation
- ✅ ARCHITECTURE.md - Complete system design
- ✅ DEVELOPMENT_GUIDE.md - Contributor guidelines
- ✅ Consolidated archive structure (sorter_versions/)
- ✅ Comprehensive documentation cross-linking
- ✅ Enhanced navigation throughout repository

**Phase 3 Complete (March 6, 2026):**
- ✅ Created comprehensive builder catalog (builder/BUILDERS.md)
- ✅ Enhanced builder/README.md with cross-references and navigation
- ✅ Updated sorter/README.md (v2.4, added Related Documentation)
- ✅ Enhanced modular_builder/README.md with cross-references
- ✅ Enhanced civitai_converter/COMFYUI_TO_CIVITAI_README.md with cross-references
- ✅ Updated KNOWLEDGE_INDEX.md with Phase 3 additions
- ✅ All tool READMEs now have "Related Documentation" sections
- ✅ Version consistency across all documentation

**Phase 4 Complete (March 7, 2026):**
- ✅ Created comprehensive INTEGRATION_PLAN.md (~15,000 words)
- ✅ Documented all tool interfaces (inputs, outputs, data formats)
- ✅ Designed unified configuration system (YAML-based)
- ✅ Planned shared metadata format (UnifiedMetadata JSON)
- ✅ Created TESTING_STRATEGY.md with 90% coverage goal
- ✅ Audited existing tests (6 files, ~5% coverage currently)
- ✅ Defined progressive coverage milestones (25% → 60% → 90%)
- ✅ Designed CI/CD pipeline with GitHub Actions
- ✅ Proposed shared library structure (lib/ directory)
- ✅ Outlined unified dashboard concept (Tkinter + web)

**Phase 5 Complete (March 7, 2026):**
- ✅ Quality assurance
- ✅ Link validation
- ✅ Repository audit
- ✅ User testing

### v2.0.0 - 2025 - "Repository Consolidation"
**Focus:** Unifying multiple separate repositories

**Achievements:**
- ✅ Consolidated multiple repos into single unified structure
- ✅ Case standardization (UPPER → lower)
- ✅ Clean folder structure implementation
- ✅ Sorter v2.0 production ready
- ✅ Archive system for legacy versions
- ✅ Migration guide for users

**Major Milestone:** All tools now in one cohesive repository

### v1.x - Pre-2025 - "Independent Development"
**Multiple Repositories Era**

**Components:**
- Individual sorter iterations (v1, v2, v2_dev)
- Separate builder collection
- Various experimental scripts

**Archived:** Multiple versions preserved in `archive/` for reference

---

## 🔢 Versioning Scheme

We follow **Semantic Versioning** (SemVer): `MAJOR.MINOR.PATCH`

### Repository Level:
- **MAJOR:** Significant restructuring, major new features, breaking changes
- **MINOR:** New features, component updates, non-breaking changes
- **PATCH:** Bug fixes, documentation updates, minor tweaks

### Component Level:
Each tool maintains independent versioning:
- Components can update independently
- Repository version reflects overall state
- Major component updates may trigger repository minor version bump

---

## 🎯 Version Roadmap

### Q2/Q3 2026 - v3.1.0 ✅ Delivered July 2026
- Sorter 3.0 (Extract Images, Manual Sort, new color engine)
- Documentation and version unification

### Q3 2026 - v3.2.0 (Planned)
- Tool integration preparation
- Unified configuration system
- Testing infrastructure
- CI/CD pipeline

### Q4 2026 - v4.0.0 (Vision)
- Unified interface for all tools
- Cross-tool workflows
- Plugin architecture
- Enhanced metadata handling

---

## 📝 Component Change Tracking

### How to Update Versions:

#### For Sorter Updates:
1. Update `sorter/version.py`
2. Update `sorter/CHANGELOG.md`
3. Update this VERSION.md
4. Update main README.md if significant

#### For Builder Suite Updates:
1. Update `builder/changelog.md`
2. Update this VERSION.md
3. Document in CONVERSATION_LOG.md

#### For Repository Updates:
1. Update this VERSION.md
2. Update CONVERSATION_LOG.md
3. Update ROADMAP.md if affects future plans
4. Commit with clear version message

---

## 🔗 Related Documentation

- [README.md](README.md) - Project overview and quick start
- [ROADMAP.md](ROADMAP.md) - Future development plans
- [CHANGELOG.md](sorter/CHANGELOG.md) - Detailed sorter changes
- [MIGRATION_GUIDE.md](MIGRATION_GUIDE.md) - Transitioning from old structure
- [CONVERSATION_LOG.md](CONVERSATION_LOG.md) - Development session tracking
- [CURATION_PLAN.md](CURATION_PLAN.md) - Ongoing overhaul plan

---

## ℹ️ Version Check

### Current Installed Version
To check which version you're using:

```powershell
# Check sorter version
python sorter/version.py

# Check repository version
# (This file - VERSION.md header)
```

### Latest Version
Always available at: https://github.com/tbmorgan70/SDXL_COMFYUI_CODE

---

**Maintained By:** Project maintainers and contributors  
**Update Frequency:** After significant changes or component updates  
**Questions?** Check [CONVERSATION_LOG.md](CONVERSATION_LOG.md) or open an issue
