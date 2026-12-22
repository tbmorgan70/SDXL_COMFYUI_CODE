# 🗺️ Development Roadmap - Unified Repository

## 🎯 Current Status (v3.13, Sorter 3.11.0, Modular Builder 3.0 — December 2026)
- ✅ Repository consolidation complete
- ✅ Clean folder structure implemented
- ✅ Sorter 3.0 production ready (Extract Images, Manual Sort/Triage, HSV color engine)
- ✅ Civitai Prep (3.1): resource hashes so Civitai auto-detects checkpoint, LoRAs and embeddings on upload
- ✅ Universal archives, YOLO face crop, PDF page stitching (3.2–3.4)
- ✅ AI Upscale with the ComfyUI upscale models (3.5)
- ✅ Manual Crop at exact preset sizes, inside Triage or on its own (3.6, 3.6.1)
- ✅ Custom-sampler workflows (Krea2, Flux) traced for Civitai Prep and reports (3.6.2)
- ✅ Find Duplicates: identical copies and look-alikes, restorable trash (3.7). Keeper rule: never a copy in a
  REJECT folder, then most pixels, then a copy in a posted folder, then the one with metadata, then the bigger file
- ✅ Cleanup (3.7.1): Sort by Checkpoint uses the workflow's checkpoint, Extract face framing, Manual Crop review
  fixes, Find Duplicates polish
- ✅ 3.7.3: Triage crop waits for a bucket; output folder for Manual Sort / Manual Crop; starred crop sizes
- ✅ Prompt Scrubber (3.8): Civitai Prep rewrites flagged prompt words from `scrub_rules.txt`, lists the rest
  in `scrub_report.txt`
- ✅ People mode for Sort by Color (3.9): skin ignored, white rooms → White, close-ups in black → Black
- ✅ Dataset Builder slice 1 (3.10): review grid, PromptGen/WD captions, style rules, trigger word, training
  folder with manifest
- ✅ Sort by Tag slice 1 (3.11): framing, pose, setting, hair color, medium, shape, size; preview with a Certainty
  slider; Unsure opens in Triage
- ✅ Modular Builder 3.0 (repo 3.12): packs by slot/theme, recipe order, theme/tag filter, save batch to the
  ComfyUI prompt file
- ✅ HTML builders available
- ✅ Legacy tools archived
- 🗑️ CivitAI converter removed; standalone ImageExtractor deprecated

## ⏭️ Next Up

- [ ] **Try Sort by Tag on a real folder** and note which groups file well. On 200 random library pictures at 35%
  certainty, Unsure got 160 for Framing, 115 for Pose, 112 for Setting, 87 for Hair Color and 38 for Medium
- [ ] Sort by Tag small gaps (from the 3.11 review):
  - copying again to a nearly full drive can be refused: files stored as `x_2.png` count as new in the space check
  - every failed file gets its own log line, by name only, so a drive that drops out mid-run could freeze the
    window for a while
  - `a.png` and `a.jpg` sharing `a.txt`: on Move the first one takes it (Triage handles this)
  - Cancel is ignored while a folder that is already indexed is being checked
  - the no-room message says "Nothing was copied" for a move too
- [ ] Sort by Tag slice 2 ([spec](docs/superpowers/specs/2026-12-22-sort-by-tag-design.md)): your own rules
  ("these tags → this folder") and two-level sorts (Setting inside Medium)
- [ ] Sort by Tag slice 3: light and tone (dark, bright, high contrast, soft) measured from the pixels
- [ ] **Slow Dataset Builder captioning**: past runs took about 8.6 s per picture, against the ~2 s expected for
  PromptGen; cause unknown

- [ ] **Modular Builder 3.0 in real use**: build recipes, point Save batch at the ComfyUI prompt file
- [ ] **Retire the legacy modular page** (`modular_prompt_builder.html`) and `modular_builder/categories/` once
  the v3 page is proven — `tools/pack_review.csv` records how every old file was mapped
- [ ] Modular Builder small gaps (from the 3.0 final review, all minor):
  - the server checks Origin but not Host (another site could read packs/recipes via DNS rebinding;
    writes are already refused)
  - a recipe named `_last` is accepted but hidden and overwritten by autosave
  - outer quotes are stripped even from `"neon" sign and "rain"` (no real pack has this)
  - `apply` prints totals, not per-source counts
  - `http://127.0.0.1:<port>/` shows a folder listing instead of opening the v3 page
  - a row pinned to a pack the filter hides keeps drawing from it (by design; dimmed only)

- [ ] **Try the Dataset Builder on a real style set** (Sirens_pinups_david_wright, pulp_motels) and grow
  `style_rules.txt`
- [ ] Dataset Builder known gaps (small, from the 3.10 review):
  - re-opening restores a saved crop even if the source image was replaced since (captions are pixel-checked, crops aren't);
    a malformed crop in `dataset.json` raises instead of being ignored
  - Write deletes the old numbered outputs before writing new ones, so a hard crash mid-write loses them
  - Stop silently drops a queued re-caption after a crop
  - style rules can leave "an" before a consonant (e.g. "An portrait") — no a/an fix-up yet
  - crop hashing and the VRAM check (`import torch`) run on the Tk thread (brief UI pause)
  - closing the WD download progress window doesn't cancel the download
  - a thumbnail that fails to load shows "…"; the status line after a model load failure is vague
- [ ] Dataset Builder slice 2 ([spec](docs/superpowers/specs/2026-12-06-dataset-builder-design.md)):
  **Add from library** (search `image_index.db` by folder, checkpoint, LoRA, prompt words, tags such as
  `tag:red_lips AND NOT tag:hat`), a background **Tag library** job to fill the tags table (WD for the whole
  library, PromptGen ~2 s/image), and linking a generated image to its reference image

- [ ] **Try People mode on a real batch** (Sort by Color → 🧍 People mode) and report which folders still
  look wrong
- [ ] People mode misses: close-ups with a light outfit but dark hair or heavy black tattoos go to Black;
  warm wood floors and tan leather can be taken for skin. A person/face detector (YOLO is already
  installed) could limit the skin mask to the person if these matter
- [ ] Classic mode still sends soft-lit white rooms to Gray; consider moving People mode's whole-room
  White/Gray split into classic mode too

- [ ] **Try the Prompt Scrubber on a real upload batch** and grow `scrub_rules.txt` with whatever Civitai
  still flags
- [ ] Prompt Scrubber polish (from review): removing a whole weighted tag leaves `(:1.2)` and a sentence
  removal leaves `shows .`; `\1` in `re:` rules is inserted literally; an old `scrub_report.txt` stays after a
  clean re-run; the log doesn't say where the report is; add `teen girls => young women` to the defaults;
  `teen_girl`-style tags never match
- [ ] Civitai Prep CLI crashes printing ⚠️/🧽 when its output is redirected on Windows (cp1252); run with
  `PYTHONIOENCODING=utf-8` until fixed. The GUI is unaffected

- [ ] **Try Sorter 3.7.1 on real folders**: Sort by Checkpoint (fewer odd folders like `00013`), Extract
  face crops, Manual Crop, Find Duplicates on a drive root
- [ ] **Manual Crop tab's model list** still reads the default upscale models folder at startup; the editor
  itself now uses the AI Upscale tab's folder
- [ ] **Output folder for the other modes** (3.7.3 covered Manual Sort and Manual Crop): check which of
  Extract, Upscale, Sort by Checkpoint etc. still lack a chooser
- [ ] The Manual Crop tab's own Size dropdown doesn't list starred sizes first (the editor does)
- [ ] **Confirm 3.6.2 on Civitai** — prep a Krea2 image and upload it; prompt, settings and resources should all appear
- [ ] **Upscaling Phase 3** — face restore, colorize, denoise ([plan](docs/UPSCALING_PLAN.md))
- [ ] Re-tune Extract's face confidence threshold (0.6) on more than one magazine

## 💡 Parked Ideas
- **Civitai Prep as a standalone one-button tool** anyone could use
- **Source Finder**: given an image, find where it came from in the indexed library (reuses the Find Duplicates index)
- **VAE auto-detection on Civitai** — still not showing after the 3.4.3 fix; cause unknown

### Ideas added November 2026 (easiest first)
1. **Pre-upload check** — dry run over a folder: images with flagged prompt words, missing resources, hashes
   that don't resolve. Changes nothing.
2. ✅ *Done in Sorter 3.8.* **Prompt Scrubber in Civitai Prep** — editable rules file (words, phrases, regex → replacement or removed)
   for Florence2 captions that Civitai flags ("teen girl", "in her late teens, or early 20s", celebrity names).
   Must clean every text chunk, not just `parameters` (workflow/prompt JSON carry the text too). Also worth a
   string-replace node after Florence2 in the ComfyUI workflow, so the prompt is clean before generating.
3. **Fast prompt search** over `image_index.db` (it already stores `parameters`) instead of re-reading files
4. **Metadata viewer/editor tab** — every chunk of one image, edit, find/replace across a folder
5. **Upload Pack chain** — Dedupe → Scrub → Prep (→ Crop/Upscale) into one output folder; grows into the
   one-button Civitai tool above
6. **Posted tracker** — remember what was uploaded so packs skip repeats
7. **Find by face** — pick a reference image, find the same person in a folder (YOLO face + ArcFace
   embeddings stored in the index; ~10 min first scan per 10k images on the 4060, then instant). Weaker on
   anime/stylized faces. Pairs with Source Finder.
8. **Group by face** — cluster the library into same-person sets
9. **LoRA dataset builder** — face group → Manual Crop → scrubbed captions → training folder.
   ✅ *Partly done in Sorter 3.10* (folders, review, crop, captions, training folder); face grouping and library search are slice 2

## 🚀 Longer-Term Features

*The original Q4 2025–Q2 2026 dates have passed; work went to the Sorter features above.*

### **Phase 1: Integration**
- [ ] **Builder Integration** - Merge HTML builder tools into main sorter
- [ ] **Unified GUI** - Single interface for all tools
- [x] **Cross-tool Workflows** - Extract → Sort and Sort → Civitai Prep chaining (3.0, 3.2)
- [x] **Enhanced Metadata** - Link-aware workflow tracing (3.1, 3.6.2)

### **Phase 2: Advanced Features**
- [ ] **Batch Processing** - Multi-folder operations
- [ ] **AI-Powered Tagging** - Automatic content classification
- [ ] **Custom Sorting Rules** - User-defined organization logic
- [ ] **Integration APIs** - Connect with external tools

### **Phase 3: Ecosystem**
- [ ] **Plugin System** - Third-party extensions
- [ ] **Cloud Sync** - Backup and sync capabilities
- [ ] **Mobile Companion** - Mobile app for quick sorting
- [ ] **Community Features** - Share sorting configurations

## 🛠️ Technical Roadmap

### **Code Quality**
- [ ] Increase test coverage to 90%+
- [ ] Add CI/CD pipeline
- [ ] Implement type hints throughout
- [ ] Add performance benchmarks

### **Architecture**
- [ ] Modular plugin architecture
- [ ] Configuration management system
- [ ] Async processing for large operations
- [ ] Database backend for metadata

### **User Experience**
- [ ] One-click installer
- [ ] Video tutorials and documentation
- [ ] Interactive help system
- [ ] Accessibility improvements

## 🔧 Development Priorities

### **High Priority**
1. **Builder Integration** - Users want unified interface
2. **Performance Optimization** - Handle larger image collections
3. **Documentation** - Comprehensive user guides

### **Medium Priority**
1. **Advanced Sorting** - More metadata options
2. **Backup/Restore** - Protect user configurations
3. **Batch Operations** - Process multiple folders

### **Low Priority**
1. **Mobile App** - Nice to have for power users
2. **Cloud Features** - Dependent on user demand
3. **Plugin Ecosystem** - After core features complete

## 📊 Success Metrics

### **User Adoption**
- GitHub stars: Target 1,000+
- Downloads: Track monthly downloads
- Issues resolved: <48 hour response time

### **Code Quality**
- Test coverage: >90%
- Code quality score: A grade
- Zero critical security issues

### **Performance**
- Sort 10,000 images in <5 minutes
- GUI response time <200ms
- Memory usage <500MB for typical operations

## 🤝 Contributing

### **How to Help**
1. **Test the tools** - Report bugs and suggestions
2. **Improve documentation** - Add examples and guides
3. **Add features** - Submit PRs for new functionality
4. **Share feedback** - Tell us what works and what doesn't

### **Development Setup**
See [Development Guide](docs/DEVELOPMENT_GUIDE.md) for complete setup instructions.

```bash
# Clone and set up development environment
git clone https://github.com/tbmorgan70/SDXL_COMFYUI_CODE.git
cd SDXL_COMFYUI_CODE
pip install -r requirements.txt

# Run tests
python -m pytest tests/

# Start development
cd sorter/
python gui.py
```

## 📅 Release Schedule

### **Minor Releases (Monthly)**
- Bug fixes and small improvements
- New sorting options
- Documentation updates

### **Major Releases (Quarterly)**
- New tool integrations
- Significant feature additions
- Performance improvements

### **LTS Releases (Yearly)**
- Stable release for production users
- Long-term support and maintenance
- Major architectural changes

---

**Join us in building the ultimate ComfyUI toolkit! 🚀**
