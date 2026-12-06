import os
import sys
from pathlib import Path

import numpy as np
import pytest

SORTER = Path(__file__).resolve().parent.parent / "sorter"
sys.path.insert(0, str(SORTER))

from core.captioner import (  # noqa: E402
    PROMPTGEN_DEFAULT_DIR, WD_DIR, PromptGen, free_vram_gb, parse_wd_tags, wd_present,
)

SMOKE_DIR = Path(r"C:\Users\tbmor\Desktop\sdxl_collection\sdxl_reference_collection"
                 r"\sdxl_reference_images2\Sirens_pinups_david_wright")


def test_parse_wd_tags_keeps_general_above_threshold_sorted():
    rows = [("general", 9), ("1girl", 0), ("blonde_hair", 0), ("hatsune_miku", 4), (">_<", 0), ("hat", 0)]
    probs = np.array([0.9, 0.99, 0.6, 0.95, 0.5, 0.2], dtype=np.float32)
    assert parse_wd_tags(probs, rows, 0.35) == [("1girl", pytest.approx(0.99)),
        ("blonde hair", pytest.approx(0.6)), (">_<", pytest.approx(0.5))]


def test_wd_present(tmp_path):
    assert not wd_present(tmp_path)
    (tmp_path / "model.onnx").write_bytes(b"x")
    (tmp_path / "selected_tags.csv").write_text("x")
    assert wd_present(tmp_path)


def test_promptgen_default_dir_matches_settings():
    from sorters.dataset_builder import DatasetSettings
    assert DatasetSettings(name="x", output_root=Path("x")).promptgen_dir == PROMPTGEN_DEFAULT_DIR


def test_wd_dir_is_under_sorter_models():
    assert WD_DIR == SORTER / "models" / "wd-eva02-large-tagger-v3"


def test_free_vram_gb_is_none_or_positive():
    v = free_vram_gb()
    assert v is None or v > 0


@pytest.mark.skipif(os.environ.get("SORTER_SLOW") != "1" or not Path(PROMPTGEN_DEFAULT_DIR).is_dir(),
                    reason="set SORTER_SLOW=1 with the PromptGen model on disk")
def test_promptgen_real_smoke():
    import torch
    from PIL import Image
    files = [p for p in sorted(SMOKE_DIR.iterdir())
             if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")][:3]
    assert files
    imgs = [Image.open(p).convert("RGB") for p in files]
    before = torch.cuda.memory_allocated()
    pg = PromptGen(PROMPTGEN_DEFAULT_DIR)
    for img in imgs:
        assert pg.tags(img) and len(pg.sentence(img)) > 20
    pg.close()
    assert torch.cuda.memory_allocated() - before < 200 * 2**20
