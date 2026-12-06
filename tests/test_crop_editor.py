import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

import customtkinter as ctk  # noqa: E402
from PIL import Image  # noqa: E402

from crop_editor import CropEditor  # noqa: E402
from sorters.crop_tool import DEFAULT_CROP_PRESET, face_seed, largest_fit  # noqa: E402

FACE = (700, 300, 800, 420)


class FakeDetector:
    available = True

    def __init__(self, boxes):
        self.boxes = [tuple(b) + (0.9,) for b in boxes]

    def detect(self, img):
        return list(self.boxes)


class StubUpscaler:
    name = "stub"

    def __init__(self, delay=0.0):
        self.delay = delay

    def upscale(self, img):
        time.sleep(self.delay)
        return img.resize((img.width * 2, img.height * 2), Image.NEAREST)


@pytest.fixture(scope="module")
def root():
    r = ctk.CTk()
    r.geometry("1000x760+40+40")
    r.update()
    yield r
    r.destroy()


def pump(root, cond, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def make_editor(root):
    made = []

    def _make(boxes=(), preset=DEFAULT_CROP_PRESET, upscaler=None, **extra):
        rec = SimpleNamespace(saved=[], errors=[], advances=0)
        det = FakeDetector(boxes)
        up = upscaler or StubUpscaler()

        def advance():
            rec.advances += 1

        ed = CropEditor(root, preset_label=preset, ai_enabled=True, model_path=Path("stub.pth"),
                        face_detector_factory=lambda: det,
                        upscaler_factory=lambda p: up,
                        on_saved=lambda p, r: rec.saved.append((p, r)),
                        on_error=lambda p, m: rec.errors.append((p, m)),
                        on_advance=advance, **extra)
        ed.pack(fill="both", expand=True)
        root.update()
        made.append(ed)
        return ed, rec

    yield _make
    for ed in made:
        ed.shutdown()
        ed.destroy()
    root.update()


def png(path, size=(1600, 1200)):
    Image.new("RGB", size, (90, 120, 150)).save(path)
    return Path(path)


def key(k, state=0):
    return SimpleNamespace(keysym=k, char=k, state=state)


def loaded(root, ed, path):
    ed.load(path)
    assert pump(root, lambda: ed.rect is not None), ed.status_text


def approx_rect(a, b, tol=0.5):
    return all(abs(getattr(a, f) - getattr(b, f)) <= tol for f in ("x", "y", "w", "h"))


# ---------------------------------------------------------------- loading

def test_load_seeds_frame_on_face(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    assert approx_rect(ed.rect, face_seed(1600, 1200, 1.0, FACE))


def test_load_without_face_uses_largest_fit(root, make_editor, tmp_path):
    ed, _ = make_editor()
    loaded(root, ed, png(tmp_path / "a.png"))
    assert approx_rect(ed.rect, largest_fit(1600, 1200, 1.0))


def test_unreadable_image_reports_and_keys_fall_through(root, make_editor, tmp_path):
    ed, _ = make_editor()
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    ed.load(bad)
    assert pump(root, lambda: ed.status_text.startswith("Cannot open"))
    assert ed.handle_key(key("Right")) is False


# ---------------------------------------------------------------- mouse

def test_drag_moves_image_with_cursor(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    x0, y0 = ed.rect.x, ed.rect.y
    scale = ed.frame_box()[2] / ed.rect.w
    ed.on_press(SimpleNamespace(x=500, y=350))
    ed.on_drag(SimpleNamespace(x=600, y=350))
    ed.on_release(SimpleNamespace(x=600, y=350))
    assert ed.rect.x == pytest.approx(x0 - 100 / scale)
    assert ed.rect.y == pytest.approx(y0)


def test_wheel_zoom_keeps_point_under_cursor(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    fx, fy, fw, _ = ed.frame_box()
    cx, cy = fx + fw * 0.3, fy + fw * 0.6
    s0 = fw / ed.rect.w
    before = (ed.rect.x + (cx - fx) / s0, ed.rect.y + (cy - fy) / s0)
    ed.on_wheel(SimpleNamespace(x=cx, y=cy, delta=120))
    fx, fy, fw, _ = ed.frame_box()
    s1 = fw / ed.rect.w
    after = (ed.rect.x + (cx - fx) / s1, ed.rect.y + (cy - fy) / s1)
    assert s1 > s0
    assert after == pytest.approx(before, abs=1e-6)


# ---------------------------------------------------------------- keys

def test_enter_saves_and_advances(root, make_editor, tmp_path):
    ed, rec = make_editor(boxes=[FACE])
    src = png(tmp_path / "a.png")
    loaded(root, ed, src)
    assert ed.handle_key(key("Return")) is True
    assert rec.advances == 1
    assert pump(root, lambda: rec.saved)
    out = tmp_path / "cropped__1024x1024" / "a.png"
    assert out.exists() and Image.open(out).size == (1024, 1024)
    assert rec.saved[0][0] == src


def test_shift_enter_saves_and_stays(root, make_editor, tmp_path):
    ed, rec = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    assert ed.handle_key(key("Return", 0x1)) is True
    assert pump(root, lambda: rec.saved)
    assert rec.advances == 0


def test_enter_before_load_does_not_save(root, make_editor, tmp_path):
    ed, rec = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    ed.load(png(tmp_path / "b.png"))
    assert ed.handle_key(key("Return")) is True
    assert ed.status_text == "Still loading…"
    assert ed.pending_saves() == 0
    pump(root, lambda: False, timeout=0.5)
    assert rec.saved == []


def test_shift_arrow_nudges_1_and_10_percent(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    x0, w = ed.rect.x, ed.rect.w
    assert ed.handle_key(key("Right", 0x1)) is True
    assert ed.rect.x == pytest.approx(x0 + 0.01 * w)
    assert ed.handle_key(key("Left", 0x5)) is True
    assert ed.rect.x == pytest.approx(x0 + 0.01 * w - 0.10 * w)


def test_plain_arrows_and_digits_fall_through(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    for k in ("Right", "Left", "1", "Delete", "Escape", "c"):
        assert ed.handle_key(key(k)) is False


def test_f_and_r_keys(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    assert ed.handle_key(key("r")) is True
    assert approx_rect(ed.rect, largest_fit(1600, 1200, 1.0))
    assert ed.handle_key(key("f")) is True
    assert approx_rect(ed.rect, face_seed(1600, 1200, 1.0, FACE))


def test_f_without_face_says_so(root, make_editor, tmp_path):
    ed, _ = make_editor()
    loaded(root, ed, png(tmp_path / "a.png"))
    assert ed.handle_key(key("f")) is True
    assert ed.status_text == "No face found"


# ---------------------------------------------------------------- presets / badge

def test_set_preset_keeps_centre_ratio_and_persists(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE])
    loaded(root, ed, png(tmp_path / "a.png"))
    c0 = (ed.rect.x + ed.rect.w / 2, ed.rect.y + ed.rect.h / 2)
    ed.set_preset("1920×1080 — 16:9 Full HD")
    c1 = (ed.rect.x + ed.rect.w / 2, ed.rect.y + ed.rect.h / 2)
    assert c1 == pytest.approx(c0, abs=1.0)
    assert ed.rect.w / ed.rect.h == pytest.approx(1920 / 1080, abs=1e-9)
    loaded(root, ed, png(tmp_path / "b.png"))
    assert ed.out_size == (1920, 1080)


def test_badge_reflects_grade(root, make_editor, tmp_path):
    ed, _ = make_editor()
    loaded(root, ed, png(tmp_path / "small.png", (400, 400)))
    assert ed.current_grade.level == "soft"
    assert ed.badge.cget("fg_color") == "#F44336"


# ---------------------------------------------------------------- performance / shutdown

def test_render_under_30ms_on_4k(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[(1800, 800, 2000, 1050)])
    noise = np.random.default_rng(0).integers(0, 255, (2160, 3840, 3), dtype=np.uint8)
    path = tmp_path / "k4.png"
    Image.fromarray(noise).save(path)
    loaded(root, ed, path)
    ed.on_press(SimpleNamespace(x=500, y=350))
    times = []
    for i in range(1, 21):
        ed.on_drag(SimpleNamespace(x=500 + i * 3, y=350 + i))
        times.append(ed.last_render_ms)
    ed.on_release(SimpleNamespace(x=560, y=370))
    assert max(times) < 30, times


def test_shutdown_waits_for_pending_saves(root, make_editor, tmp_path):
    ed, rec = make_editor(upscaler=StubUpscaler(delay=0.3))
    loaded(root, ed, png(tmp_path / "s.png", (600, 600)))        # 600 -> 1024 needs AI
    ed.handle_key(key("Return", 0x1))
    ed.handle_key(key("Return", 0x1))
    assert ed.pending_saves() == 2
    ed.shutdown()
    assert ed.pending_saves() == 0 and len(rec.saved) == 2
    assert all(r.method == "AI stub" for _, r in rec.saved)


# ---------------------------------------------------------------- review fixes

@pytest.mark.parametrize("size", [(2432, 1664), (1792, 2304), (6000, 4000)])
def test_large_non_square_images_render(root, make_editor, tmp_path, size):
    ed, _ = make_editor()
    loaded(root, ed, png(tmp_path / "big.png", size))
    ed.render(sharp=True)                    # must not raise
    ed.on_wheel(SimpleNamespace(x=300, y=300, delta=-120 * 5))   # zoom out to the edge
    ed.render(sharp=True)
    assert ed.canvas.itemcget(ed._img_item, "state") == "normal"


def test_destroying_host_with_pending_saves_does_not_raise(root, tmp_path):
    host = ctk.CTkToplevel(root)
    label = ctk.CTkLabel(host, text="")      # created first, so destroyed first
    label.pack()
    up = StubUpscaler(delay=0.3)
    ed = CropEditor(host, preset_label=DEFAULT_CROP_PRESET, ai_enabled=True,
                    model_path=Path("stub.pth"), face_detector_factory=lambda: FakeDetector([]),
                    upscaler_factory=lambda p: up,
                    on_saved=lambda p, r: label.configure(text=r.path.name))
    ed.pack(fill="both", expand=True)
    loaded(root, ed, png(tmp_path / "s.png", (600, 600)))
    ed.handle_key(key("Return", 0x1))
    ed.handle_key(key("Return", 0x1))
    host.destroy()                           # must not raise
    root.update()
    assert len(list((tmp_path / "cropped__1024x1024").glob("s*.png"))) == 2


# ---------------------------------------------------------------- 3.6.1: Tab / O / fast navigation

from sorters.crop_tool import CROP_SIZE_PRESETS, step_preset  # noqa: E402

SIZED = {k: v for k, v in CROP_SIZE_PRESETS.items() if isinstance(v, tuple)}
PORTRAIT_2_3 = next(k for k, v in SIZED.items() if v == (832, 1216))


def test_tab_and_shift_tab_step_presets(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE], preset=PORTRAIT_2_3)
    loaded(root, ed, png(tmp_path / "a.png"))
    c0 = (ed.rect.x + ed.rect.w / 2, ed.rect.y + ed.rect.h / 2)
    assert ed.handle_key(key("Tab")) is True
    assert ed.preset_label == step_preset(SIZED, PORTRAIT_2_3, +1)
    assert ed.preset_menu.get() == ed.preset_label
    c1 = (ed.rect.x + ed.rect.w / 2, ed.rect.y + ed.rect.h / 2)
    assert c1 == pytest.approx(c0, abs=1.0)
    assert ed.handle_key(key("Tab", 0x1)) is True            # Shift+Tab
    assert ed.preset_label == PORTRAIT_2_3
    assert ed.handle_key(key("ISO_Left_Tab")) is True
    assert ed.preset_label == step_preset(SIZED, PORTRAIT_2_3, -1)


def test_tab_works_while_loading(root, make_editor, tmp_path):
    ed, _ = make_editor(preset=PORTRAIT_2_3)
    ed.load(png(tmp_path / "a.png"))
    assert ed.handle_key(key("Tab")) is True                 # not left to focus traversal
    assert ed.preset_label != PORTRAIT_2_3


def test_o_flips_to_existing_landscape_preset(root, make_editor, tmp_path):
    ed, _ = make_editor(boxes=[FACE], preset=PORTRAIT_2_3)
    loaded(root, ed, png(tmp_path / "a.png"))
    assert ed.handle_key(key("o")) is True
    assert ed.out_size == (1216, 832)
    assert ed.preset_label in SIZED


def test_o_adds_custom_when_flipped_size_is_not_a_preset(root, make_editor, tmp_path):
    a4 = next(k for k, v in SIZED.items() if v == (1086, 1536))
    ed, _ = make_editor(boxes=[FACE], preset=a4)
    loaded(root, ed, png(tmp_path / "a.png"))
    ed.handle_key(key("O"))
    assert ed.out_size == (1536, 1086)
    assert ed.preset_label == "Custom 1536×1086"
    assert ed.preset_label in ed.preset_menu.cget("values")
    ed.handle_key(key("o"))
    assert ed.out_size == (1086, 1536) and ed.preset_label == a4


class SlowDetector(FakeDetector):
    def __init__(self, delay):
        super().__init__([])
        self.delay, self.calls = delay, 0

    def detect(self, img):
        self.calls += 1
        time.sleep(self.delay)
        return []


def test_skipped_images_are_not_loaded(root, tmp_path):
    det = SlowDetector(0.25)
    ed = CropEditor(root, preset_label=DEFAULT_CROP_PRESET, ai_enabled=False, model_path=None,
                    face_detector_factory=lambda: det)
    ed.pack(fill="both", expand=True)
    try:
        paths = [png(tmp_path / f"{i:02d}.png", (800, 600)) for i in range(12)]
        for i, p in enumerate(paths):                         # holding → through 12 images
            ed.load(p, prefetch=paths[(i + 1) % len(paths)])
        t0 = time.time()
        assert pump(root, lambda: ed.rect is not None)
        assert ed.path == paths[-1]
        assert time.time() - t0 < 1.5                         # not 12 x 0.25 s
        assert det.calls <= 4
    finally:
        ed.shutdown()
        ed.destroy()


# ---------------------------------------------------------------- 3.7.1 fixes

class NoDetector:
    available = False

    def detect(self, img):
        return []


def _bare_editor(root, made, **kw):
    args = dict(preset_label=DEFAULT_CROP_PRESET, ai_enabled=True, model_path=None,
                face_detector_factory=lambda: FakeDetector([]),
                upscaler_factory=lambda p: StubUpscaler())
    args.update(kw)
    ed = CropEditor(root, **args)
    ed.pack(fill="both", expand=True)
    root.update()
    made.append(ed)
    return ed


@pytest.fixture
def bare(root):
    made = []
    yield lambda **kw: _bare_editor(root, made, **kw)
    for ed in made:
        ed.shutdown()
        ed.destroy()
    root.update()


def test_editor_lists_models_from_the_given_folder(root, bare, tmp_path):
    models = tmp_path / "models"
    models.mkdir()
    (models / "MyUpscaler_4x.pth").write_bytes(b"x")
    ed = bare(models_dir=str(models))
    assert "MyUpscaler_4x" in ed.model_menu.cget("values")
    assert ed.model_path == models / "MyUpscaler_4x.pth"


def test_badge_says_resize_when_no_model_is_set(root, bare, tmp_path):
    empty = tmp_path / "none"
    empty.mkdir()
    ed = bare(models_dir=str(empty))
    loaded(root, ed, png(tmp_path / "small.png", (600, 600)))     # 600 -> 1024: enlarges
    assert ed.current_grade.level == "upscale"
    assert "resize" in ed.current_grade.label and "AI" not in ed.current_grade.label


def test_f_without_a_face_detector_says_so(root, bare, tmp_path):
    ed = bare(face_detector_factory=lambda: NoDetector())
    loaded(root, ed, png(tmp_path / "a.png"))
    ed.handle_key(key("f"))
    assert ed.status_text != "No face found"
    assert "face detection" in ed.status_text.lower()


def test_enter_on_an_unreadable_image_does_not_say_still_loading(root, bare, tmp_path):
    bad = tmp_path / "broken.png"
    bad.write_bytes(b"not an image")
    ed = bare()
    ed.load(bad)
    assert pump(root, lambda: ed.status_text.startswith("Cannot open"))
    assert ed.handle_key(key("Return")) is True
    assert "Still loading" not in ed.status_text
    assert ed.status_text.startswith("Cannot open")


def test_shift_arrow_while_loading_is_swallowed(root, bare, tmp_path):
    ed = bare()
    ed.load(png(tmp_path / "a.png"))
    assert ed.rect is None
    assert ed.handle_key(key("Right", 0x1)) is True
    assert ed.handle_key(key("Left", 0x1)) is True


def test_custom_size_dialog_takes_focus_and_applies(root, bare, tmp_path):
    ed = bare()
    loaded(root, ed, png(tmp_path / "a.png"))
    seen = {}

    def answer():
        dialogs = [w for w in root.winfo_children() if isinstance(w, ctk.CTkInputDialog)]
        if not dialogs:
            root.after(50, answer)
            return
        d = dialogs[0]
        focus = d.focus_get()
        seen["focus"] = str(focus) if focus is not None else ""
        seen["dialog"] = str(d)
        d._entry.insert(0, "1200x1500")
        d._ok_event()

    root.after(400, answer)
    ed._on_preset_menu("Custom...")
    assert seen["focus"].startswith(seen["dialog"]), seen
    assert ed.out_size == (1200, 1500)


# ---------------------------------------------------------------- confirm mode

def test_confirm_mode_returns_rect_and_writes_nothing(root, bare, tmp_path):
    got = []
    ed = bare(preset_label=PORTRAIT_2_3, ai_enabled=False, model_path=None,
              face_detector_factory=lambda: None,
              on_confirm=lambda p, r, label: got.append((p, r, label)))
    img = png(tmp_path / "a.png")
    loaded(root, ed, img)
    assert ed.save(advance=False)
    assert got[0][0] == img and got[0][2].startswith("832×1216")
    assert abs(got[0][1].w / got[0][1].h - 832 / 1216) < 1e-6
    assert sorted(p.name for p in tmp_path.iterdir()) == [img.name]


def test_confirm_mode_still_advances_and_skips_the_saver(root, bare, tmp_path):
    got, adv = [], []
    ed = bare(on_confirm=lambda p, r, label: got.append(p), on_advance=lambda: adv.append(1))
    loaded(root, ed, png(tmp_path / "a.png"))
    assert ed.save(advance=True)
    assert len(got) == 1 and adv == [1]
    assert ed._pending == 0


def test_confirm_mode_before_load_does_nothing(root, bare, tmp_path):
    got = []
    ed = bare(on_confirm=lambda p, r, label: got.append(p))
    ed.load(png(tmp_path / "a.png"))
    assert ed.save(advance=False) is False
    assert got == []
