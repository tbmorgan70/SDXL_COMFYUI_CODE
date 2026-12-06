"""
Sorter 2.0 - Main Interface

Simple, rob            print("1. 🎯 Sort by Base Checkpoint (Most Used)")
            print("2. 🔍 Search & Sort by Metadata")
            print("3. 🌈 Sort by Color")
            print("4. 📂 Flatten Image Folders")
            print("5. 🧹 Cleanup Filenames & Remove Metadata")
            print("6. 📝 Generate Enhanced Metadata Reports")
            print("7. 🧪 Test Metadata Extraction")
            print("8. 📊 View Previous Session Logs")mand-line interface for all sorting operations.
Built for reliability with large batches and comprehensive error handling.

Features:
- Base checkpoint sorting (your #1 priority)
- Metadata search and filtering  
- Color sorting (from existing sorter)
- Flatten images (from existing sorter)
- Comprehensive logging and diagnostics
- Progress tracking for large batches
"""

import os
import sys
import json
import re
from pathlib import Path
from datetime import datetime

# Add current directory to path for imports
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
sys.path.append(parent_dir)

from core.metadata_engine import MetadataExtractor, MetadataAnalyzer
from core.diagnostics import SortLogger
from version import VERSION
from sorters.checkpoint_sorter import CheckpointSorter
from sorters.metadata_search import MetadataSearchSorter
from sorters.color_sorter import ColorSorter
from sorters.image_flattener import ImageFlattener
from sorters.image_extractor import (ImageExtractorSorter, CROP_PRESETS,
                                     SUPPORTED_EXTENSIONS, FACE_FRAMING_PRESETS,
                                     DEFAULT_FACE_FRAMING, PDF_MODES)
from sorters.civitai_prep import CivitaiPrep
from sorters.upscaler import (Upscaler, UpscaleSorter, UPSCALE_PRESETS,
                              DEFAULT_UPSCALE_PRESET, TARGET_SIZES,
                              DEFAULT_TARGET_SIZE, OUTPUT_FORMATS,
                              resolve_preset, list_upscale_models,
                              DEFAULT_MODELS_DIR as DEFAULT_UPSCALE_MODELS_DIR)

class SorterV2:
    """Main interface for Sorter 2.0"""
    
    def __init__(self):
        self.logger = SortLogger()
        print(f"🚀 Sorter {VERSION} - Advanced ComfyUI Image Organizer")
        print("=" * 60)
    
    def main_menu(self):
        """Display main menu and handle user choices"""
        while True:
            print("\n📋 SORTING OPTIONS:")
            print("1. 🎯 Sort by Base Checkpoint (Most Used)")
            print("2. 🔍 Search & Sort by Metadata")
            print("3. 🌈 Sort by Color")
            print("4. 📂 Flatten Image Folders")
            print("5. 📦 Extract Images from Files (PDF/EPUB/CBZ…)")
            print("6. 🔍 AI Upscale (models from ComfyUI)")
            print("7. 🏷️ Civitai Prep (embed resource hashes for upload)")
            print("8. 📊 View Previous Session Logs")
            print("0. ❌ Exit")

            choice = input("\nChoose option (0-8): ").strip()

            if choice == "1":
                self.sort_by_checkpoint()
            elif choice == "2":
                self.search_and_sort()
            elif choice == "3":
                self.sort_by_color()
            elif choice == "4":
                self.flatten_images()
            elif choice == "5":
                self.extract_images()
            elif choice == "6":
                self.ai_upscale()
            elif choice == "7":
                self.civitai_prep()
            elif choice == "8":
                self.view_session_logs()
            elif choice == "0":
                print("👋 Goodbye!")
                break
            else:
                print("❌ Invalid choice. Please try again.")
    
    def sort_by_checkpoint(self):
        """Sort images by base checkpoint - your #1 priority feature"""
        print("\n🎯 SORT BY BASE CHECKPOINT")
        print("-" * 40)
        
        # Get user inputs
        source_dir = self._get_directory_input("Enter source directory")
        if not source_dir:
            return
        
        # Count PNG files
        png_count = len([f for f in os.listdir(source_dir) if f.lower().endswith('.png')])
        if png_count == 0:
            print("❌ No PNG files found in source directory")
            return
        
        print(f"📊 Found {png_count} PNG files to sort")
        
        # Get output directory
        output_dir = input("Enter output directory (or press Enter for 'sorted'): ").strip().strip('"\'')
        if not output_dir:
            output_dir = os.path.join(source_dir, "sorted")
        
        # Operation type
        move_files = input("Move files? (y/n, default=n): ").lower() == 'y'
        operation = "MOVE" if move_files else "COPY"
        
        # Create metadata files
        create_metadata = input("Create metadata files? (y/n, default=y): ").lower() != 'n'
        
        # Renaming options
        rename_files = input("Rename files with sequential numbering? (y/n, default=n): ").lower() == 'y'
        user_prefix = ""
        if rename_files:
            user_prefix = input("Enter prefix for renamed files (e.g. 'nova_skyrift'): ").strip()
            if not user_prefix:
                print("❌ Prefix is required for renaming")
                rename_files = False
        
        # Advanced grouping options
        print("\n🎯 GROUPING OPTIONS:")
        print("1. By checkpoint only (default)")
        print("2. By checkpoint + LoRA stack combination")
        
        grouping_choice = input("Choose grouping method (1-2, default=1): ").strip()
        group_by_lora_stack = grouping_choice == "2"
        
        if group_by_lora_stack:
            print("📝 Note: Images will be grouped by both checkpoint AND LoRA combinations")
        
        # Confirm before starting
        print(f"\n📋 CONFIRMATION:")
        print(f"   Source: {source_dir}")
        print(f"   Output: {output_dir}")
        print(f"   Files: {png_count} PNG files")
        print(f"   Operation: {operation}")
        print(f"   Metadata files: {'Yes' if create_metadata else 'No'}")
        print(f"   Grouping: {'Checkpoint + LoRA Stack' if group_by_lora_stack else 'Checkpoint Only'}")
        print(f"   Rename files: {'Yes' if rename_files else 'No'}")
        if rename_files and user_prefix:
            print(f"   Naming pattern: {user_prefix}_img1, {user_prefix}_img2, etc.")
        
        confirm = input("\nProceed? (y/n): ").lower()
        if confirm != 'y':
            print("❌ Operation cancelled")
            return
        
        # Start sorting
        try:
            sorter = CheckpointSorter(self.logger)
            
            print(f"\n🚀 Starting checkpoint sorting...")
            results = sorter.sort_by_checkpoint(
                source_dir=source_dir,
                output_dir=output_dir,
                move_files=move_files,
                create_metadata_files=create_metadata,
                rename_files=rename_files,
                user_prefix=user_prefix,
                group_by_lora_stack=group_by_lora_stack
            )
            
            # Show results
            stats = results['sorter_stats']
            print(f"\n✅ SORTING COMPLETE!")
            print(f"   Sorted: {stats['sorted_images']}/{stats['total_images']} images")
            print(f"   Folders created: {stats['folders_created']}")
            print(f"   Unknown checkpoints: {stats['unknown_checkpoint']}")

            if input("\nRun Civitai Prep on sorted output? (y/n, default=n): ").lower() == 'y':
                self._chain_civitai_prep(output_dir)

            # Offer to open output folder
            if input("\nOpen output folder? (y/n): ").lower() == 'y':
                os.startfile(output_dir)
                
        except Exception as e:
            print(f"❌ Error during sorting: {e}")
            self.logger.log_error(f"Checkpoint sorting failed: {str(e)}", source_dir, "Sorting Error")
    
    def search_and_sort(self):
        """Search and sort by metadata content"""
        print("\n🔍 SEARCH & SORT BY METADATA")
        print("-" * 40)
        
        # Get user inputs
        source_dir = self._get_directory_input("Enter source directory")
        if not source_dir:
            return
        
        print("\n🎯 SEARCH OPTIONS:")
        print("1. Search for specific LoRA")
        print("2. Search for prompt keywords")
        print("3. Custom metadata search")
        
        search_type = input("Choose search type (1-3): ").strip()
        
        if search_type == "1":
            self._search_for_lora(source_dir)
        elif search_type == "2":
            self._search_for_keywords(source_dir)
        elif search_type == "3":
            self._custom_search(source_dir)
        else:
            print("❌ Invalid choice")
    
    def _search_for_lora(self, source_dir: str):
        """Search for specific LoRA"""
        lora_name = input("Enter LoRA name to search for (e.g., 'Nova_Skyrift'): ").strip()
        if not lora_name:
            print("❌ LoRA name required")
            return
        
        output_dir = input("Enter output directory (or press Enter for auto): ").strip().strip('"\'')
        if not output_dir:
            clean_lora = lora_name.replace(' ', '_').replace('/', '_').replace('\\', '_')
            output_dir = os.path.join(source_dir, f"lora_{clean_lora}")
        
        move_files = input("Move files? (y/n, default=n): ").lower() == 'y'
        
        # Confirm and execute
        png_count = len([f for f in os.listdir(source_dir) if f.lower().endswith('.png')])
        print(f"\n📋 Searching {png_count} PNG files for LoRA: {lora_name}")
        
        if input("Proceed? (y/n): ").lower() == 'y':
            try:
                sorter = MetadataSearchSorter(self.logger)
                results = sorter.search_specific_lora(source_dir, output_dir, lora_name, move_files)
                
                stats = results['search_stats']
                print(f"\n✅ Search complete!")
                print(f"   Found: {stats['images_matched']} matching images")
                print(f"   Sorted: {stats['images_sorted']} images")
                
                if input("Open output folder? (y/n): ").lower() == 'y':
                    os.startfile(output_dir)
                    
            except Exception as e:
                print(f"❌ Search failed: {e}")
    
    def _search_for_keywords(self, source_dir: str):
        """Search for prompt keywords"""
        keywords_input = input("Enter keywords to search for (separated by commas): ").strip()
        if not keywords_input:
            print("❌ Keywords required")
            return
        
        keywords = [k.strip() for k in keywords_input.split(',') if k.strip()]
        
        output_dir = input("Enter output directory (or press Enter for auto): ").strip().strip('"\'')
        if not output_dir:
            output_dir = os.path.join(source_dir, "keyword_search")
        
        move_files = input("Move files? (y/n, default=n): ").lower() == 'y'
        require_all = input("Require ALL keywords? (y/n, default=n): ").lower() == 'y'
        
        # Confirm and execute
        png_count = len([f for f in os.listdir(source_dir) if f.lower().endswith('.png')])
        logic = "AND" if require_all else "OR"
        print(f"\n📋 Searching {png_count} PNG files for keywords: {keywords} ({logic} logic)")
        
        if input("Proceed? (y/n): ").lower() == 'y':
            try:
                sorter = MetadataSearchSorter(self.logger)
                results = sorter.search_by_prompt_keywords(source_dir, output_dir, keywords, move_files, require_all)
                
                stats = results['search_stats']
                print(f"\n✅ Search complete!")
                print(f"   Found: {stats['images_matched']} matching images")
                print(f"   Sorted: {stats['images_sorted']} images")
                
                if input("Open output folder? (y/n): ").lower() == 'y':
                    os.startfile(output_dir)
                    
            except Exception as e:
                print(f"❌ Search failed: {e}")
    
    def _custom_search(self, source_dir: str):
        """Custom metadata search"""
        search_terms_input = input("Enter search terms (separated by commas): ").strip()
        if not search_terms_input:
            print("❌ Search terms required")
            return
        
        search_terms = [t.strip() for t in search_terms_input.split(',') if t.strip()]
        
        print("\nSearch mode:")
        print("1. ANY term matches (OR logic)")
        print("2. ALL terms must match (AND logic)")
        print("3. Exact match")
        
        mode_choice = input("Choose mode (1-3, default=1): ").strip() or "1"
        search_modes = {"1": "any", "2": "all", "3": "exact"}
        search_mode = search_modes.get(mode_choice, "any")
        
        output_dir = input("Enter output directory (or press Enter for auto): ").strip().strip('"\'')
        if not output_dir:
            output_dir = os.path.join(source_dir, "custom_search")
        
        move_files = input("Move files? (y/n, default=n): ").lower() == 'y'
        case_sensitive = input("Case sensitive search? (y/n, default=n): ").lower() == 'y'
        
        # Confirm and execute
        png_count = len([f for f in os.listdir(source_dir) if f.lower().endswith('.png')])
        print(f"\n📋 Custom search configuration:")
        print(f"   Files: {png_count} PNG files")
        print(f"   Terms: {search_terms}")
        print(f"   Mode: {search_mode.upper()}")
        print(f"   Case sensitive: {case_sensitive}")
        
        if input("Proceed? (y/n): ").lower() == 'y':
            try:
                sorter = MetadataSearchSorter(self.logger)
                results = sorter.search_and_sort(
                    source_dir=source_dir,
                    output_dir=output_dir,
                    search_terms=search_terms,
                    search_mode=search_mode,
                    move_files=move_files,
                    case_sensitive=case_sensitive
                )
                
                stats = results['search_stats']
                print(f"\n✅ Search complete!")
                print(f"   Found: {stats['images_matched']} matching images")
                print(f"   Sorted: {stats['images_sorted']} images")
                
                if input("Open output folder? (y/n): ").lower() == 'y':
                    os.startfile(output_dir)
                    
            except Exception as e:
                print(f"❌ Search failed: {e}")
    
    def sort_by_color(self):
        """Sort images by dominant color"""
        print("\n🌈 SORT BY COLOR")
        print("-" * 40)
        
        source_dir = self._get_directory_input("Enter source directory")
        if not source_dir:
            return
        
        # Count images first
        from pathlib import Path
        source_path = Path(source_dir)
        image_extensions = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.webp'}
        image_files = []
        
        for ext in image_extensions:
            image_files.extend(source_path.glob(f'*{ext}'))
            image_files.extend(source_path.glob(f'*{ext.upper()}'))
        
        print(f"📊 Found {len(image_files)} image files to sort")
        
        if len(image_files) == 0:
            print("❌ No image files found")
            return
        
        output_dir = input("Enter output directory (or press Enter for 'color_sorted'): ").strip().strip('"\'')
        if not output_dir:
            output_dir = os.path.join(source_dir, "color_sorted")
        
        move_files = input("Move files? (y/n, default=n): ").strip().lower() == 'y'
        create_metadata = input("Create metadata files? (y/n, default=y): ").strip().lower() != 'n'
        
        # Renaming options
        rename_files = input("Rename files with sequential numbering? (y/n, default=n): ").strip().lower() == 'y'
        user_prefix = ""
        if rename_files:
            user_prefix = input("Enter filename prefix (optional, e.g. 'myproject'): ").strip()
        
        # Color tuning (press Enter to accept defaults)
        print("\n🎛️  COLOR TUNING (press Enter for defaults):")

        def _pct_input(prompt, default):
            raw = input(f"{prompt} (0-100, default={default:.0f}): ").strip()
            try:
                return max(0.0, min(1.0, float(raw) / 100.0)) if raw else default / 100.0
            except ValueError:
                return default / 100.0

        black_level = _pct_input("Black level — darker than this = black", 12)
        white_level = _pct_input("White level — brighter (and colorless) = white", 90)
        gray_sat = _pct_input("Color purity — below this saturation = gray", 15)
        neutral_dominance = _pct_input("Neutral dominance — % neutral needed to beat top color", 75)
        people_mode = input("People mode — ignore skin so people photos sort by clothes/room? (y/n, default=n): ").strip().lower() == 'y'
        
        # Confirmation
        print(f"\n📋 CONFIRMATION:")
        print(f"   Source: {source_dir}")
        print(f"   Output: {output_dir}")
        print(f"   Files: {len(image_files)} image files")
        print(f"   Operation: {'MOVE' if move_files else 'COPY'}")
        print(f"   Metadata files: {'Yes' if create_metadata else 'No'}")
        print(f"   Rename files: {'Yes' if rename_files else 'No'}")
        if rename_files:
            if user_prefix:
                print(f"   Prefix: '{user_prefix}' (e.g. {user_prefix}_red_img1.png)")
            else:
                print(f"   Naming: color_img# format (e.g. red_img1.png)")
        print(f"   Tuning: Black {black_level:.0%} / White {white_level:.0%} / Purity {gray_sat:.0%} / Neutral dom. {neutral_dominance:.0%}")
        print(f"   People mode: {'ON (skin ignored)' if people_mode else 'Off'}")

        if input("\nProceed? (y/n): ").strip().lower() != 'y':
            print("❌ Operation cancelled")
            return
        
        # Execute color sorting
        print("🚀 Starting color sorting...")
        
        color_sorter = ColorSorter(self.logger)
        success = color_sorter.sort_by_color(
            source_dir=source_dir,
            output_dir=output_dir,
            move_files=move_files,
            create_metadata=create_metadata,
            black_level=black_level,
            white_level=white_level,
            gray_sat=gray_sat,
            neutral_dominance=neutral_dominance,
            people_mode=people_mode,
            rename_files=rename_files,
            user_prefix=user_prefix
        )
        
        if success:
            print("✅ COLOR SORTING COMPLETE!")

            if input("\nRun Civitai Prep on sorted output? (y/n, default=n): ").strip().lower() == 'y':
                self._chain_civitai_prep(output_dir)

            if input("\nOpen output folder? (y/n): ").strip().lower() == 'y':
                import subprocess
                subprocess.run(['explorer', os.path.abspath(output_dir)], shell=True)
        else:
            print("❌ Color sorting failed")
    
    def flatten_images(self):
        """Flatten nested image folders into a single directory"""
        print("\n📂 FLATTEN IMAGE FOLDERS")
        print("-" * 40)
        
        source_dir = self._get_directory_input("Enter source directory with nested folders")
        if not source_dir:
            return
        
        # Preview first
        flattener = ImageFlattener(self.logger)
        preview_data = flattener.preview_flatten(source_dir)
        
        if preview_data['total_images'] == 0:
            print("❌ No image files found in directory or subdirectories")
            return
        
        print(f"\n🤔 Continue with flattening?")
        target_dir = input("Enter target directory (or press Enter for 'flattened'): ").strip().strip('"\'')
        if not target_dir:
            target_dir = os.path.join(source_dir, "flattened")
        
        move_files = input("Move files? (y/n, default=n): ").strip().lower() == 'y'
        remove_empty = input("Remove empty directories? (y/n, default=y): ").strip().lower() != 'n'
        
        # Confirmation
        print(f"\n📋 CONFIRMATION:")
        print(f"   Source: {source_dir}")
        print(f"   Target: {target_dir}")
        print(f"   Images: {preview_data['total_images']} files")
        print(f"   Folders: {preview_data['folders']} folders")
        print(f"   Operation: {'MOVE' if move_files else 'COPY'}")
        print(f"   Remove empty dirs: {'Yes' if remove_empty else 'No'}")
        print(f"   Duplicates to rename: {preview_data['duplicates']}")
        
        if input("\nProceed? (y/n): ").strip().lower() != 'y':
            print("❌ Operation cancelled")
            return
        
        # Execute flattening
        print("🚀 Starting image flattening...")
        
        success = flattener.flatten_images(
            source_dir=source_dir,
            target_dir=target_dir,
            move_files=move_files,
            remove_empty_dirs=remove_empty
        )
        
        if success:
            print("✅ IMAGE FLATTENING COMPLETE!")
            if input("\nOpen target folder? (y/n): ").strip().lower() == 'y':
                import subprocess
                subprocess.run(['explorer', os.path.abspath(target_dir)], shell=True)
        else:
            print("❌ Image flattening failed")
    
    def extract_images(self):
        """Extract images from PDF/EPUB/MOBI/CBZ/CBR files with optional crop."""
        print("\n📦 EXTRACT IMAGES FROM FILES")
        print("-" * 40)
        print(f"Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")

        # --- Input: file(s) or directory ---
        print("\nInput options:")
        print("  1. Single file")
        print("  2. Directory (all supported files inside)")
        input_choice = input("Choose (1-2, default=1): ").strip() or "1"

        input_paths = []
        if input_choice == "2":
            src = self._get_directory_input("Enter source directory")
            if not src:
                return
            input_paths = [src]
        else:
            filepath = input("Enter file path: ").strip().strip('"\'')
            if not filepath or not os.path.isfile(filepath):
                print("❌ File not found")
                return
            input_paths = [filepath]

        # --- Output directory ---
        output_dir = input("Enter output directory (or press Enter for 'extracted_images'): ").strip().strip('"\'')
        if not output_dir:
            output_dir = "extracted_images"

        folder_prefix = input("Folder prefix for subfolders (optional): ").strip()

        # --- Minimum dimensions ---
        try:
            min_w = int(input("Minimum width  (default 512): ").strip() or 512)
            min_h = int(input("Minimum height (default 512): ").strip() or 512)
        except ValueError:
            min_w = min_h = 512

        # --- Crop preset ---
        preset_keys = list(CROP_PRESETS.keys())
        print("\n📐 CROP SIZE PRESETS:")
        for i, key in enumerate(preset_keys):
            print(f"  {i:2d}. {key}")
        try:
            preset_idx = int(input(f"Choose preset (0-{len(preset_keys)-1}, default=0 None): ").strip() or 0)
            preset_idx = max(0, min(preset_idx, len(preset_keys) - 1))
        except ValueError:
            preset_idx = 0

        preset_label = preset_keys[preset_idx]
        crop_size = CROP_PRESETS[preset_label]

        if crop_size == "custom":
            try:
                cw = int(input("  Custom width  (px): ").strip())
                ch = int(input("  Custom height (px): ").strip())
                crop_size = (cw, ch)
            except ValueError:
                print("  Invalid dimensions — no crop applied")
                crop_size = None

        # --- Crop mode ---
        crop_mode = "none"
        face_zoom = 2.2
        max_upscale = 1.0
        if crop_size:
            print("\n✂️  CROP MODE:")
            print("  1. Center fill (default)")
            print("  2. Face-centered (YOLO face model; falls back to center crop)")
            mode_choice = input("Choose (1-2, default=1): ").strip() or "1"
            crop_mode = "face" if mode_choice == "2" else "center"
            if crop_mode == "face":
                framing_keys = list(FACE_FRAMING_PRESETS.keys())
                default_idx = framing_keys.index(DEFAULT_FACE_FRAMING)
                print("\n  🖼️  FRAMING — how much of the subject to keep:")
                for i, key in enumerate(framing_keys):
                    mark = " (default)" if i == default_idx else ""
                    print(f"    {i}. {key}{mark}")
                try:
                    raw = input(f"  Choose (0-{len(framing_keys)-1}, default={default_idx}): ").strip()
                    idx = int(raw) if raw else default_idx
                    idx = max(0, min(idx, len(framing_keys) - 1))
                except ValueError:
                    idx = default_idx
                face_zoom = FACE_FRAMING_PRESETS[framing_keys[idx]]
                allow_up = input("  Allow upscaling for tighter framing "
                                 "(softer images)? (y/n, default=n): ").strip().lower() == 'y'
                max_upscale = 4.0 if allow_up else 1.0

        # --- AI upscale on demand ---
        upscaler = None
        if crop_size and input("\n🔍 AI upscale crops whose source is too small? "
                               "(y/n, default=n): ").strip().lower() == 'y':
            preset = self._choose_upscale_preset()
            model = resolve_preset(preset, DEFAULT_UPSCALE_MODELS_DIR)
            if model is None:
                print(f"   ⚠️ No upscale models in {DEFAULT_UPSCALE_MODELS_DIR} — continuing without AI")
            else:
                upscaler = Upscaler(model, log=self.logger.log_info)
                print(f"   Using {model.name}")

        # --- PDF page handling ---
        pdf_keys = list(PDF_MODES.keys())
        print("\n📄 PDF PAGES (scanned pages are often stored as split strips):")
        for i, key in enumerate(pdf_keys):
            print(f"  {i}. {key}")
        try:
            raw = input(f"Choose (0-{len(pdf_keys)-1}, default=0): ").strip()
            pdf_idx = int(raw) if raw else 0
            pdf_idx = max(0, min(pdf_idx, len(pdf_keys) - 1))
        except ValueError:
            pdf_idx = 0
        pdf_mode = PDF_MODES[pdf_keys[pdf_idx]]

        # --- Confirm ---
        print(f"\n📋 CONFIRMATION:")
        print(f"   Input:      {input_paths}")
        print(f"   Output:     {output_dir}")
        print(f"   Min size:   {min_w}×{min_h}")
        print(f"   Crop:       {preset_label}  mode={crop_mode}")
        print(f"   PDF mode:   {pdf_keys[pdf_idx]}")

        if input("\nProceed? (y/n): ").strip().lower() != 'y':
            print("❌ Cancelled")
            return

        # --- Run extraction ---
        try:
            extractor = ImageExtractorSorter(
                logger=self.logger,
                min_width=min_w,
                min_height=min_h,
                output_dir=output_dir,
                folder_prefix=folder_prefix,
                crop_size=crop_size,
                crop_mode=crop_mode,
                face_zoom=face_zoom,
                pdf_mode=pdf_mode,
                max_upscale=max_upscale,
                upscaler=upscaler,
            )
            try:
                results = extractor.process_paths(input_paths)
            finally:
                if upscaler is not None:
                    upscaler.close()

            print(f"\n✅ EXTRACTION COMPLETE!")
            print(f"   Files processed:  {results['total_files']}")
            print(f"   Images extracted: {results['total_extracted']}")
            if results.get('ai_upscaled'):
                print(f"   AI-upscaled:      {results['ai_upscaled']} crop(s)")
            print(f"   Output:           {results['output_dir']}")

        except Exception as e:
            print(f"❌ Extraction failed: {e}")
            self.logger.log_error(f"Image extraction failed: {e}", str(input_paths), "Extraction Error")
            return

        # --- Optional chain to sort ---
        if results['total_extracted'] == 0:
            return

        print("\n🔗 CHAIN TO SORTING (optional)")
        print("   Sort the extracted images now?")
        print("   1. Sort by Checkpoint")
        print("   2. Sort by Color")
        print("   3. Flatten into single folder")
        print("   0. No — done")

        chain_choice = input("Choose (0-3, default=0): ").strip() or "0"

        extracted_dir = results['output_dir']

        if chain_choice == "1":
            self.source_dir = extracted_dir  # pre-fill for sort method
            # Temporarily override source so sort_by_checkpoint picks it up
            orig = input
            print(f"\n→ Running checkpoint sort on: {extracted_dir}")
            self.sort_by_checkpoint()
        elif chain_choice == "2":
            print(f"\n→ Running color sort on: {extracted_dir}")
            self.sort_by_color()
        elif chain_choice == "3":
            print(f"\n→ Running flatten on: {extracted_dir}")
            self.flatten_images()

    def _chain_civitai_prep(self, output_dir: str):
        """Run Civitai Prep in-place over a sorted output tree (CLI chain)."""
        models_dir = input(
            "Models directory (Enter for D:\\ComfyUI_windows_portable\\ComfyUI\\models): "
        ).strip().strip('"\'') or r"D:\ComfyUI_windows_portable\ComfyUI\models"
        if not os.path.isdir(models_dir):
            print(f"⚠️ Civitai Prep skipped: models dir not found ({models_dir})")
            return
        try:
            print("🏷️ Running Civitai Prep on sorted output...")
            prep = CivitaiPrep(self.logger, models_dir, api_lookup=True)
            report = prep.process_folder(output_dir, recursive=True, enrich=True)
            stats = report['stats']
            print(f"🏷️ Civitai Prep: {stats['written']} PNGs updated in place, "
                  f"{stats['resources_linked']} resource links embedded")
            for name, kind in report['unresolved'].items():
                print(f"   ⚠️ unresolved {kind}: {name}")
        except Exception as e:
            print(f"⚠️ Civitai Prep failed: {e}")
            self.logger.log_error(f"Chained Civitai Prep failed: {e}", output_dir, "Civitai Prep")

    def _choose_upscale_preset(self) -> str:
        """Prompt for a content preset; returns its label."""
        keys = list(UPSCALE_PRESETS.keys())
        default_idx = keys.index(DEFAULT_UPSCALE_PRESET)
        print("   Content type:")
        for i, k in enumerate(keys):
            print(f"     {i}. {k}{' (default)' if i == default_idx else ''}")
        try:
            raw = input(f"   Choose (0-{len(keys)-1}, default={default_idx}): ").strip()
            idx = max(0, min(int(raw) if raw else default_idx, len(keys) - 1))
        except ValueError:
            idx = default_idx
        return keys[idx]

    def ai_upscale(self):
        """Upscale a folder of images with the ComfyUI upscale models."""
        print("\n🔍 AI UPSCALE")
        print("-" * 40)

        source_dir = self._get_directory_input("Enter folder of images to upscale")
        if not source_dir:
            return

        models_dir = input(f"Models folder (Enter for {DEFAULT_UPSCALE_MODELS_DIR}): "
                           ).strip().strip('"\'') or DEFAULT_UPSCALE_MODELS_DIR
        models = list_upscale_models(models_dir)
        if not models:
            print(f"❌ No upscale models found in {models_dir}")
            return

        preset = self._choose_upscale_preset()
        model = resolve_preset(preset, models_dir)
        print(f"   Using {model.name}  ({len(models)} model(s) available)")

        size_keys = list(TARGET_SIZES.keys())
        default_idx = size_keys.index(DEFAULT_TARGET_SIZE)
        print("\nTarget long edge:")
        for i, k in enumerate(size_keys):
            print(f"  {i}. {k}{' (default)' if i == default_idx else ''}")
        try:
            raw = input(f"Choose (0-{len(size_keys)-1}, default={default_idx}): ").strip()
            target = TARGET_SIZES[size_keys[max(0, min(int(raw) if raw else default_idx,
                                                      len(size_keys) - 1))]]
        except ValueError:
            target = TARGET_SIZES[DEFAULT_TARGET_SIZE]
        if target == "custom":
            try:
                target = int(input("  Long edge in px (256-16384): ").strip())
                if not 256 <= target <= 16384:
                    raise ValueError
            except ValueError:
                print("❌ Invalid size")
                return

        fmt_keys = list(OUTPUT_FORMATS.keys())
        print("\nOutput format:")
        for i, k in enumerate(fmt_keys):
            print(f"  {i}. {k}")
        fmt = OUTPUT_FORMATS[fmt_keys[1]] if input(
            "Choose (0-1, default=0): ").strip() == "1" else OUTPUT_FORMATS[fmt_keys[0]]

        recursive = input("Include subfolders? (y/n, default=n): ").strip().lower() == 'y'
        output_dir = input("Output folder (Enter for a new folder inside the source): "
                           ).strip().strip('"\'') or None

        print(f"\n📋 CONFIRMATION:")
        print(f"   Source:    {source_dir}")
        print(f"   Model:     {model.name}")
        print(f"   Long edge: {target} px")
        print(f"   Format:    {fmt.upper()}")
        print(f"   Subfolders:{' yes' if recursive else ' no'}")
        if input("\nProceed? (y/n): ").strip().lower() != 'y':
            print("❌ Cancelled")
            return

        try:
            sorter = UpscaleSorter(self.logger, model, target_long_edge=target,
                                   output_dir=output_dir, output_format=fmt,
                                   preset_label=preset)
            result = sorter.process_folder(source_dir, recursive=recursive)
            s = result['stats']
            print(f"\n✅ UPSCALE COMPLETE!")
            print(f"   Upscaled:      {s['upscaled']}")
            print(f"   Already large: {s['already_large']} (copied unchanged)")
            print(f"   Failed:        {s['failed']}")
            print(f"   Output:        {result['output_dir']}")
            if input("\nOpen output folder? (y/n): ").strip().lower() == 'y':
                os.startfile(result['output_dir'])
        except Exception as e:
            print(f"❌ AI upscale failed: {e}")
            self.logger.log_error(f"AI upscale failed: {e}", source_dir, "AI Upscale")

    def civitai_prep(self):
        """Embed Civitai-recognizable resource hashes into PNG metadata."""
        print("\n🏷️ CIVITAI PREP")
        print("-" * 40)
        print("Rewrites PNGs with Model/LoRA/VAE hashes so Civitai")
        print("auto-detects every resource when you upload.")

        source_dir = self._get_directory_input("Enter folder of images to prep")
        if not source_dir:
            return

        models_dir = input(
            "Models directory (Enter for D:\\ComfyUI_windows_portable\\ComfyUI\\models): "
        ).strip().strip('"\'') or r"D:\ComfyUI_windows_portable\ComfyUI\models"
        if not os.path.isdir(models_dir):
            print(f"❌ Models directory not found: {models_dir}")
            return

        enrich = input("Look up resources on Civitai API? (y/n, default=y): ").strip().lower() != 'n'
        in_place = input("Rewrite originals in place? (y/n, default=n = copies to 'civitai_ready'): ").strip().lower() == 'y'
        strip = input("Strip ComfyUI workflow JSON from output? (y/n, default=n): ").strip().lower() == 'y'

        png_count = len([f for f in os.listdir(source_dir) if f.lower().endswith('.png')])
        print(f"\n📋 CONFIRMATION:")
        print(f"   Source:   {source_dir}  ({png_count} PNGs)")
        print(f"   Models:   {models_dir}")
        print(f"   API:      {'on' if enrich else 'off'}")
        print(f"   Output:   {'IN PLACE' if in_place else 'civitai_ready/ copies'}")
        print(f"   Workflow: {'stripped' if strip else 'preserved'}")

        if input("\nProceed? (y/n): ").strip().lower() != 'y':
            print("❌ Cancelled")
            return

        try:
            prep = CivitaiPrep(self.logger, models_dir, api_lookup=enrich)
            report = prep.process_folder(
                source_dir,
                in_place=in_place,
                clean_level='strip' if strip else 'keep',
                enrich=enrich,
            )
            stats = report['stats']
            print(f"\n✅ CIVITAI PREP COMPLETE!")
            print(f"   Written:          {stats['written']}")
            print(f"   Resources linked: {stats['resources_linked']}")
            print(f"   No metadata:      {stats['skipped_no_metadata']}")
            print(f"   Failed:           {stats['failed']}")
            if report['unresolved']:
                print(f"   ⚠️ Unresolved:")
                for name, kind in report['unresolved'].items():
                    print(f"      {kind}: {name}")
            print(f"   Output: {report['output_dir']}")

            if input("\nOpen output folder? (y/n): ").strip().lower() == 'y':
                os.startfile(report['output_dir'])

        except Exception as e:
            print(f"❌ Civitai Prep failed: {e}")
            self.logger.log_error(f"Civitai Prep failed: {e}", source_dir, "Civitai Prep")

    def view_session_logs(self):
        """View previous session logs"""
        print("\n📊 SESSION LOGS")
        print("-" * 40)
        
        logs_dir = os.path.join(os.getcwd(), "sort_logs")
        if not os.path.exists(logs_dir):
            print("❌ No logs directory found")
            return
        
        log_files = [f for f in os.listdir(logs_dir) if f.startswith('sort_') and f.endswith('.log')]
        
        if not log_files:
            print("❌ No log files found")
            return
        
        print(f"📋 Found {len(log_files)} log files:")
        for i, log_file in enumerate(sorted(log_files, reverse=True)[:5]):
            print(f"   {i+1}. {log_file}")
        
        choice = input("Enter number to view log (or press Enter to skip): ").strip()
        
        try:
            index = int(choice) - 1
            if 0 <= index < len(log_files):
                log_path = os.path.join(logs_dir, sorted(log_files, reverse=True)[index])
                print(f"\n📄 Viewing: {log_files[index]}")
                print("-" * 60)
                
                with open(log_path, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                    # Show last 50 lines
                    for line in lines[-50:]:
                        print(line.rstrip())
        except (ValueError, IndexError):
            print("❌ Invalid selection")
    
    def _get_directory_input(self, prompt: str) -> str:
        """Get and validate directory input from user"""
        directory = input(f"{prompt}: ").strip().strip('"\'')
        
        if not directory:
            print("❌ Directory path required")
            return ""
        
        if not os.path.exists(directory):
            print(f"❌ Directory not found: {directory}")
            return ""
        
        if not os.path.isdir(directory):
            print(f"❌ Path is not a directory: {directory}")
            return ""
        
        return directory


def main():
    """Main entry point"""
    try:
        sorter = SorterV2()
        sorter.main_menu()
    except KeyboardInterrupt:
        print("\n\n👋 Exiting Sorter 3.5.0...")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        print("Please report this issue.")


if __name__ == "__main__":
    main()
