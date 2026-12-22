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


def test_promptgen_processor_failure_releases_the_loaded_model(monkeypatch):
    import weakref
    import transformers
    import core.captioner as captioner

    loaded = []

    class FakeModel:
        def to(self, device):
            return self

        def eval(self):
            return self

    def fake_model(*a, **k):
        model = FakeModel()
        loaded.append(weakref.ref(model))
        return model

    def broken_processor(*a, **k):
        raise OSError("preprocessor_config.json missing")

    released = []
    monkeypatch.setattr(transformers.AutoModelForCausalLM, "from_pretrained", fake_model)
    monkeypatch.setattr(transformers.AutoProcessor, "from_pretrained", broken_processor)
    monkeypatch.setattr(captioner, "_release_gpu",
                        lambda: released.append([ref() is None for ref in loaded]))
    with pytest.raises(OSError, match="preprocessor_config"):
        PromptGen("unused", device="cpu")
    assert released == [[True]]          # the model was dropped before the GPU cache was emptied


def test_wd_cache_key_includes_the_threshold():
    from core.captioner import WDTagger, wd_cache_name
    from dataset_window import model_names
    from sorters.dataset_builder import DatasetSettings

    low = DatasetSettings(name="x", output_root="x", tagger="wd", wd_threshold=0.35)
    high = DatasetSettings(name="x", output_root="x", tagger="wd", wd_threshold=0.5)
    assert model_names(low)[1] == wd_cache_name(0.35) == f"{WDTagger.name}@0.35"
    assert model_names(high)[1] == f"{WDTagger.name}@0.5"
    assert model_names(DatasetSettings(name="x", output_root="x"))[1] == PromptGen.name


@pytest.fixture
def fake_wd(tmp_path, monkeypatch):
    """A model folder plus a stand-in onnxruntime; .providers is what the session ends up
    with, .imports records the import order, .broken makes importing that name fail."""
    import builtins
    from types import SimpleNamespace

    (tmp_path / "selected_tags.csv").write_text("name,category\n1girl,0\n", encoding="utf-8")
    state = SimpleNamespace(dir=tmp_path, imports=[], broken=None,
                            providers=["CUDAExecutionProvider", "CPUExecutionProvider"])

    class Session:
        def __init__(self, path, providers=None):
            pass

        def get_inputs(self):
            return [SimpleNamespace(name="input", shape=[None, 448, 448, 3])]

        def get_providers(self):
            return state.providers

    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(InferenceSession=Session))
    real_import = builtins.__import__

    def spy(name, *a, **k):
        if name in ("torch", "onnxruntime"):
            state.imports.append(name)
            if name == state.broken:
                raise OSError("a DLL is missing")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", spy)
    return state


def test_wd_tagger_loads_torch_before_onnxruntime(fake_wd):
    from core.captioner import WDTagger
    WDTagger(fake_wd.dir)
    assert fake_wd.imports[:2] == ["torch", "onnxruntime"]


def test_wd_tagger_reports_gpu(fake_wd):
    from core.captioner import WDTagger
    assert WDTagger(fake_wd.dir).on_gpu is True


def test_wd_tagger_reports_cpu_fallback(fake_wd):
    from core.captioner import WDTagger
    fake_wd.providers = ["CPUExecutionProvider"]
    assert WDTagger(fake_wd.dir).on_gpu is False


def test_wd_tagger_still_loads_when_torch_is_broken(fake_wd):
    from core.captioner import WDTagger
    fake_wd.providers, fake_wd.broken = ["CPUExecutionProvider"], "torch"
    assert WDTagger(fake_wd.dir).on_gpu is False
    assert "torch" in fake_wd.imports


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
