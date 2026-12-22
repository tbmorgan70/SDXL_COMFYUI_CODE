"""Caption backends for the Dataset Builder: Florence-2 PromptGen and the WD tagger.

torch / transformers / onnxruntime / huggingface_hub are imported lazily so that
importing this module (and so starting the GUI) stays cheap.
"""
from __future__ import annotations

import csv
import gc
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import numpy as np
from PIL import Image

PROMPTGEN_DEFAULT_DIR = r"D:\ComfyUI_windows_portable\ComfyUI\models\LLM\Florence-2-large-PromptGen-v2.0"
WD_REPO = "SmilingWolf/wd-eva02-large-tagger-v3"
WD_DIR = Path(__file__).resolve().parent.parent / "models" / "wd-eva02-large-tagger-v3"
WD_FILES = ("model.onnx", "selected_tags.csv")
MIN_FREE_VRAM_GB = 2.5

# Tags whose underscores are part of the face, not word separators.
KAOMOJI = {"0_0", "(o)_(o)", "+_+", "+_-", "._.", "<o>_<o>", "<|>_<|>", "=_=", ">_<", "3_3", "6_9",
           ">_o", "@_@", "^_^", "o_o", "u_u", "x_x", "|_|", "||_||"}

_WD_GENERAL = 0


@dataclass
class CaptionResult:
    tags: List[Tuple[str, Optional[float]]]
    sentence: str


def free_vram_gb() -> Optional[float]:
    """Free VRAM in GB, or None when CUDA is unavailable."""
    try:
        import torch
        if not torch.cuda.is_available():
            return None
        free, _total = torch.cuda.mem_get_info()
        return free / 2 ** 30
    except Exception:
        return None


def _release_gpu() -> None:
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()


class PromptGen:
    name = "promptgen-v2"

    def __init__(self, model_dir: str, device: Optional[str] = None):
        import torch
        from unittest.mock import patch
        from transformers import AutoModelForCausalLM, AutoProcessor
        from transformers.dynamic_module_utils import get_imports

        self._torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.dtype = torch.float16 if self.device.startswith("cuda") else torch.float32

        def no_flash(filename):
            return [i for i in get_imports(filename) if i != "flash_attn"]

        with patch("transformers.dynamic_module_utils.get_imports", no_flash):
            self.model = AutoModelForCausalLM.from_pretrained(
                model_dir, trust_remote_code=True, torch_dtype=self.dtype,
                attn_implementation="sdpa").to(self.device).eval()
        try:
            self.proc = AutoProcessor.from_pretrained(model_dir, trust_remote_code=True, use_fast=False)
        except BaseException:
            self.__dict__.pop("model", None)        # don't leave the weights on the GPU
            _release_gpu()
            raise

    def _run(self, task: str, img: Image.Image) -> str:
        img = img.convert("RGB")
        inp = self.proc(text=task, images=img, return_tensors="pt").to(self.device, self.dtype)
        with self._torch.no_grad():
            ids = self.model.generate(input_ids=inp["input_ids"], pixel_values=inp["pixel_values"],
                                      max_new_tokens=512, num_beams=3, do_sample=False)
        text = self.proc.batch_decode(ids, skip_special_tokens=False)[0]
        return self.proc.post_process_generation(text, task=task, image_size=img.size)[task]

    def tags(self, img: Image.Image) -> List[Tuple[str, None]]:
        out = self._run("<GENERATE_TAGS>", img)
        return [(t.strip(), None) for t in out.split(",") if t.strip()]

    def sentence(self, img: Image.Image) -> str:
        return self._run("<MORE_DETAILED_CAPTION>", img).strip()

    def close(self) -> None:
        self.__dict__.pop("model", None)
        self.__dict__.pop("proc", None)
        _release_gpu()


def parse_wd_tags(probs: np.ndarray, tag_rows: List[Tuple[str, int]],
                  threshold: float) -> List[Tuple[str, float]]:
    """General-category tags at or above threshold, highest probability first."""
    kept = []
    for p, (name, category) in zip(probs, tag_rows):
        if category != _WD_GENERAL or p < threshold:
            continue
        kept.append((name if name in KAOMOJI else name.replace("_", " "), float(p)))
    kept.sort(key=lambda t: -t[1])
    return kept


class WDTagger:
    name = "wd-eva02-large-v3"

    def __init__(self, model_dir: Path, threshold: float = 0.35):
        # torch ships the CUDA and cuDNN DLLs onnxruntime needs. Without them on the
        # DLL path the session quietly falls back to the CPU, many times slower.
        try:
            import torch  # noqa: F401
        except (ImportError, OSError):
            pass
        import onnxruntime as ort

        model_dir = Path(model_dir)
        self.threshold = threshold
        self.name = wd_cache_name(threshold)    # tags differ per threshold, so does the cache key
        self.session = ort.InferenceSession(
            str(model_dir / "model.onnx"),
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        self.on_gpu = "CUDAExecutionProvider" in self.session.get_providers()
        inp = self.session.get_inputs()[0]
        self._input_name = inp.name
        self.size = int(inp.shape[1])
        with open(model_dir / "selected_tags.csv", newline="", encoding="utf-8") as f:
            self.rows = [(r["name"], int(r["category"])) for r in csv.DictReader(f)]

    def _prepare(self, img: Image.Image) -> np.ndarray:
        img = img.convert("RGB")
        side = max(img.size)
        canvas = Image.new("RGB", (side, side), (255, 255, 255))
        canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
        if side != self.size:
            canvas = canvas.resize((self.size, self.size), Image.BICUBIC)
        arr = np.asarray(canvas, dtype=np.float32)[:, :, ::-1]  # RGB -> BGR
        return np.ascontiguousarray(arr)[None, ...]

    def tags(self, img: Image.Image) -> List[Tuple[str, float]]:
        probs = self.session.run(None, {self._input_name: self._prepare(img)})[0][0]
        return parse_wd_tags(probs, self.rows, self.threshold)

    def close(self) -> None:
        self.__dict__.pop("session", None)
        _release_gpu()


def wd_cache_name(threshold: float) -> str:
    """Index cache key for WD tags at this threshold, e.g. "wd-eva02-large-v3@0.35"."""
    return f"{WDTagger.name}@{threshold:g}"


def wd_present(model_dir: Path = WD_DIR) -> bool:
    return all((Path(model_dir) / n).is_file() for n in WD_FILES)


def wd_download_size() -> int:
    """Bytes to download for the WD tagger files."""
    from huggingface_hub import HfApi
    info = HfApi().model_info(WD_REPO, files_metadata=True, timeout=10)
    return sum(s.size or 0 for s in info.siblings if s.rfilename in WD_FILES)


def download_wd(model_dir: Path = WD_DIR, progress: Optional[Callable[[str], None]] = None) -> None:
    from huggingface_hub import hf_hub_download
    Path(model_dir).mkdir(parents=True, exist_ok=True)
    for name in WD_FILES:
        if progress:
            progress(name)
        hf_hub_download(WD_REPO, name, local_dir=str(model_dir))
