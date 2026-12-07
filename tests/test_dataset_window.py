import gc
import os
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

import customtkinter as ctk  # noqa: E402
from PIL import Image  # noqa: E402

import dataset_window  # noqa: E402
from core.captioner import PromptGen  # noqa: E402
from core.image_index import ImageIndex  # noqa: E402
from dataset_window import SENTENCE_TASK, DatasetWindow  # noqa: E402
from sorters.crop_tool import DEFAULT_CROP_PRESET, CropRect  # noqa: E402
from sorters.dataset_builder import (DatasetSettings, apply_manifest, build_items,  # noqa: E402
                                     load_manifest)

N_IMAGES = 5            # the last one starts unticked


@pytest.fixture(scope="module")
def root():
    r = ctk.CTk()
    r.withdraw()
    yield r
    r.destroy()


def pump(root, cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if cond():
            return True
        time.sleep(0.01)
    return False


class FakeCaptioner:
    """Stands in for PromptGen: same name (the cache key), counts calls."""
    name = PromptGen.name

    def __init__(self, text="a woman at the beach", delay=0.0, fail_at=None):
        self.text, self.delay, self.fail_at = text, delay, fail_at
        self.calls = 0          # sentence() calls
        self.tag_calls = 0
        self.closed = 0
        self.sizes = []

    def tags(self, img):
        self.tag_calls += 1
        return [("1girl", None), ("hat", None)]

    def sentence(self, img):
        self.calls += 1
        self.sizes.append(img.size)
        time.sleep(self.delay)
        if self.fail_at == self.calls:
            raise RuntimeError("model choked")
        return self.text

    def close(self):
        self.closed += 1


def base_image(seed):
    tiny = np.random.default_rng(seed).integers(0, 255, (4, 3, 3), dtype=np.uint8)
    return Image.fromarray(tiny).resize((120, 160), Image.BICUBIC)


@pytest.fixture
def setup(tmp_path):
    sorter_dir = tmp_path / "sorter"
    sorter_dir.mkdir()
    (sorter_dir / "style_rules.default.txt").write_text("vintage => (remove)\n", encoding="utf-8")
    (sorter_dir / "scrub_rules.txt").write_text("teen => (flag)\n", encoding="utf-8")
    folder = tmp_path / "lib"
    folder.mkdir()
    for i in range(N_IMAGES):
        base_image(i).save(folder / f"img{i}.png")
    index = ImageIndex(tmp_path / "idx.db")
    index.scan([str(folder)], workers=1)

    def fresh_items():
        items = build_items(index.rows([str(folder)]), [], [])
        items[-1].ticked = False
        return items

    settings = DatasetSettings(name="ds", output_root=str(tmp_path / "out"), trigger="trig")
    ns = SimpleNamespace(index=index, items=fresh_items(), fresh_items=fresh_items,
                         settings=settings, sorter_dir=sorter_dir, logs=[], windows=[],
                         out=tmp_path / "out" / "ds")
    yield ns
    for w in ns.windows:
        if w.winfo_exists():
            w.destroy()
    gc.collect()
    index.close()


def open_window(root, setup, factory, items=None):
    win = DatasetWindow(root, setup.index, setup.items if items is None else items,
                        setup.settings, setup.logs.append, captioner_factory=factory,
                        sorter_dir=setup.sorter_dir)
    setup.windows.append(win)
    root.update()
    return win


def test_caption_all_fills_items_uses_cache_and_closes(root, setup):
    fake = FakeCaptioner()
    win = open_window(root, setup, lambda s: (fake, None))
    win.caption_all()
    assert win.busy
    assert pump(root, lambda: not win.busy)
    items = setup.items
    assert all(i.sentence for i in items if i.ticked)
    assert all(i.sentence is None for i in items if not i.ticked)
    assert all(i.tags == [("1girl", None), ("hat", None)] for i in items if i.ticked)
    assert fake.closed == 1
    calls, tag_calls = fake.calls, fake.tag_calls
    assert calls == N_IMAGES - 1
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    assert fake.calls == calls                       # second run is served from the index cache

    # A second window with fresh items on the same index: no model is even loaded
    loads = []
    items2 = setup.fresh_items()
    win2 = open_window(root, setup, lambda s: loads.append(s) or (fake, None), items=items2)
    win2.caption_all()
    assert pump(root, lambda: not win2.busy)
    assert loads == []
    assert (fake.calls, fake.tag_calls) == (calls, tag_calls)
    assert all(i.sentence == "a woman at the beach" for i in items2 if i.ticked)
    assert win2.composed(items2[0]).text == "trig, 1girl, hat, a woman at the beach"


def test_reopen_fills_items_from_the_index_cache_without_a_model(root, setup):
    win = open_window(root, setup, lambda s: (FakeCaptioner(), None))
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    loads = []
    items2 = setup.fresh_items()
    win2 = open_window(root, setup, lambda s: loads.append(s) or (FakeCaptioner(), None), items=items2)
    assert pump(root, lambda: not win2.busy)
    assert loads == []
    assert all(i.sentence == "a woman at the beach" and i.tags == [("1girl", None), ("hat", None)]
               for i in items2 if i.ticked)
    assert items2[-1].sentence is None                # never captioned: nothing cached


def test_reopen_and_write_keeps_the_written_captions(root, setup, monkeypatch):
    asked = []
    monkeypatch.setattr(dataset_window.messagebox, "askyesno",
                        lambda title, msg, **k: asked.append(msg) or "Replace" in msg)
    win = open_window(root, setup, lambda s: (FakeCaptioner(), None))
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    win.write()
    assert pump(root, lambda: not win.busy)
    first = (setup.out / "0001.txt").read_text(encoding="utf-8")
    assert first == "trig, 1girl, hat, a woman at the beach"
    win.destroy()

    # Re-open as the main window does: fresh items + the saved manifest, then Write right away
    loads = []
    items2 = setup.fresh_items()
    apply_manifest(items2, load_manifest(setup.out), setup.out)
    win2 = open_window(root, setup, lambda s: loads.append(s) or (FakeCaptioner(), None), items=items2)
    assert pump(root, lambda: not win2.busy)
    win2.write()
    assert pump(root, lambda: not win2.busy and win2.last_write is not None)
    assert (setup.out / "0001.txt").read_text(encoding="utf-8") == first
    assert loads == []
    assert all("Replace" in q for q in asked)


def test_changing_the_wd_threshold_retags_instead_of_using_old_tags(root, setup):
    from dataclasses import replace
    from core.captioner import wd_cache_name

    class FakeWD:
        def __init__(self, threshold):
            self.name, self.threshold = wd_cache_name(threshold), threshold

        def tags(self, img):
            return [("1girl", 0.9)] + ([("hat", 0.4)] if self.threshold < 0.4 else [])

        def close(self):
            pass

    def factory(settings):
        loads.append(settings.wd_threshold)
        return FakeCaptioner(), FakeWD(settings.wd_threshold)

    loads = []
    setup.settings = replace(setup.settings, tagger="wd", wd_threshold=0.35)
    win = open_window(root, setup, factory)
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    assert setup.items[0].tags == [("1girl", 0.9), ("hat", 0.4)]

    setup.settings = replace(setup.settings, wd_threshold=0.5)
    items2 = setup.fresh_items()
    win2 = open_window(root, setup, factory, items=items2)
    assert pump(root, lambda: not win2.busy)
    assert items2[0].tags is None and items2[0].sentence == "a woman at the beach"
    win2.caption_all()
    assert pump(root, lambda: not win2.busy)
    assert loads == [0.35, 0.5]
    assert items2[0].tags == [("1girl", 0.9)]


def test_stop_mid_run_keeps_finished_results_and_closes(root, setup):
    fake = FakeCaptioner(delay=0.2)
    win = open_window(root, setup, lambda s: (fake, None))
    win.caption_all()
    assert pump(root, lambda: any(i.sentence for i in setup.items))
    win.stop()
    assert pump(root, lambda: not win.busy)
    done = [i for i in setup.items if i.sentence]
    assert 1 <= len(done) < N_IMAGES - 1
    assert fake.closed == 1
    for item in done:                                 # finished results are in the cache
        assert setup.index.get_caption(item.pixel, fake.name, SENTENCE_TASK) == fake.text


def test_failed_image_marks_error_and_run_continues(root, setup):
    fake = FakeCaptioner(fail_at=2)
    win = open_window(root, setup, lambda s: (fake, None))
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    failed = setup.items[1]
    assert failed.error and "model choked" in failed.error and failed.sentence is None
    assert "error" in dataset_window.badges(failed, win.composed(failed))
    others = [i for n, i in enumerate(setup.items) if i.ticked and n != 1]
    assert all(i.sentence == fake.text and i.error is None for i in others)
    assert fake.closed == 1


def test_model_load_failure_ends_run_with_message_and_caches_nothing(root, setup, monkeypatch):
    shown = []
    monkeypatch.setattr(dataset_window.messagebox, "showerror",
                        lambda title, msg, **k: shown.append(msg))

    def broken(settings):
        raise OSError("weights missing")

    win = open_window(root, setup, broken)
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    assert shown and "weights missing" in shown[0] and setup.settings.promptgen_dir in shown[0]
    assert all(i.sentence is None for i in setup.items)
    assert setup.index.get_caption(setup.items[0].pixel, PromptGen.name, SENTENCE_TASK) is None


def test_flagged_blocks_write_until_edited(root, setup, monkeypatch):
    warned = []
    monkeypatch.setattr(dataset_window.messagebox, "showwarning",
                        lambda title, msg, **k: warned.append(msg))
    fake = FakeCaptioner(text="a teen at the pool")
    win = open_window(root, setup, lambda s: (fake, None))
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    for n in range(1, N_IMAGES - 1):        # only image 0 stays flagged
        win.toggle(n)
    assert win.write() is None
    assert warned and "img0.png" in warned[0]
    assert not (setup.out / "0001.txt").exists()
    win.set_edit(0, "a young woman at the pool")
    win.write()
    assert pump(root, lambda: not win.busy)
    assert (setup.out / "0001.txt").read_text(encoding="utf-8").endswith("a young woman at the pool")
    assert not (setup.out / "0002.txt").exists()
    assert win.last_write.written == 1
    assert any("Wrote 1" in line for line in setup.logs)


def test_rewrite_asks_first_and_no_keeps_the_old_files(root, setup, monkeypatch):
    answers, asked = [], []
    monkeypatch.setattr(dataset_window.messagebox, "askyesno",
                        lambda title, msg, **k: asked.append(msg) or answers.pop(0))
    win = open_window(root, setup, lambda s: (FakeCaptioner(), None))
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    win.write()                                       # first write: nothing to replace, no question
    assert pump(root, lambda: not win.busy)
    assert asked == []
    first = (setup.out / "0001.txt").read_text(encoding="utf-8")
    manifest = (setup.out / "dataset.json").read_text(encoding="utf-8")

    win.set_edit(0, "second take")
    answers.append(False)
    assert win.write() is None and not win.busy
    assert len(asked) == 1 and "Replace the files this dataset wrote before?" in asked[0]
    assert (setup.out / "0001.txt").read_text(encoding="utf-8") == first
    assert (setup.out / "dataset.json").read_text(encoding="utf-8") == manifest

    answers.append(True)
    win.write()
    assert pump(root, lambda: not win.busy)
    assert len(asked) == 2
    assert (setup.out / "0001.txt").read_text(encoding="utf-8") == "second take"


def test_uncaptioned_ticked_images_ask_before_writing_trigger_only(root, setup, monkeypatch):
    asked, answers = [], [False, True]
    monkeypatch.setattr(dataset_window.messagebox, "askyesno",
                        lambda title, msg, **k: asked.append((msg, k)) or answers.pop(0))
    fake = FakeCaptioner(fail_at=2)
    win = open_window(root, setup, lambda s: (fake, None))
    for n in range(2, N_IMAGES - 1):
        win.toggle(n)                                 # ticked: img0, img1
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    assert setup.items[1].error.startswith("caption failed")
    win.toggle(2)                                     # ticked, never captioned
    assert win.write() is None and not win.busy
    msg, kwargs = asked[0]
    assert "2 ticked images have no caption (1 failed)" in msg
    assert "img1.png" in msg and "img2.png" in msg and "img0.png" not in msg
    assert "Caption kept images" in msg and kwargs.get("default") == "no"
    assert not (setup.out / "0001.txt").exists()

    win.write()                                       # Yes: written with the trigger word only
    assert pump(root, lambda: not win.busy and win.last_write is not None)
    assert (setup.out / "0002.txt").read_text(encoding="utf-8") == "trig"


def test_write_refuses_when_the_folder_holds_the_users_own_numbered_files(root, setup, monkeypatch):
    warned = []
    monkeypatch.setattr(dataset_window.messagebox, "showwarning",
                        lambda title, msg, **k: warned.append(msg))
    win = open_window(root, setup, lambda s: (FakeCaptioner(), None))
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    mine = setup.out / "0002.png"
    mine.write_bytes(b"mine")
    assert win.write() is None and not win.busy
    assert warned and "0002.png" in warned[0]
    assert mine.read_bytes() == b"mine"
    assert not (setup.out / "0001.txt").exists() and not (setup.out / "dataset.json").exists()


def test_apply_crop_recaptions_and_marks_stale_edit(root, setup):
    fake = FakeCaptioner()
    win = open_window(root, setup, lambda s: (fake, None))
    win.caption_all()
    assert pump(root, lambda: not win.busy)
    calls = fake.calls
    item = setup.items[0]
    win.set_edit(0, "my own words")
    rect = CropRect(10, 20, 60, 60)
    win.apply_crop(0, rect, DEFAULT_CROP_PRESET)
    assert item.crop == rect and item.crop_preset == DEFAULT_CROP_PRESET
    assert item.crop_pixel and item.crop_pixel != item.pixel
    assert item.stale and item.sentence is None
    assert pump(root, lambda: not win.busy)
    assert fake.calls == calls + 1
    assert fake.sizes[-1] == (60, 60)                 # captioned from the cropped pixels
    assert item.sentence == fake.text
    assert win.composed(item).text == "my own words"  # the edit is kept
    win.set_edit(0, None)                             # reset to generated
    assert not item.stale and win.composed(item).text.startswith("trig, ")


def key(win, keysym):
    return win.on_key(SimpleNamespace(keysym=keysym, widget=win, state=0))


def test_crop_mode_enter_confirms_and_esc_cancels(root, setup, monkeypatch):
    import crop_editor
    monkeypatch.setattr(crop_editor, "_default_face_detector", lambda log: None)
    fake = FakeCaptioner()
    win = open_window(root, setup, lambda s: (fake, None))
    item = setup.items[0]
    win.select(0)
    key(win, "c")
    assert win._editor is not None
    key(win, "Escape")
    assert win._editor is None and item.crop is None
    key(win, "c")
    assert pump(root, lambda: win._editor.rect is not None)
    key(win, "Return")
    assert pump(root, lambda: win._editor is None and not win.busy)
    assert item.crop is not None and item.crop_preset == DEFAULT_CROP_PRESET
    assert fake.sizes == [(120, 120)]                 # square preset, largest fit in 120x160
    assert item.sentence == fake.text


def test_thumbnail_click_selects_and_takes_keyboard_focus(root, setup, monkeypatch):
    win = open_window(root, setup, lambda s: (FakeCaptioner(), None))
    focused = []
    monkeypatch.setattr(win, "focus_set", lambda: focused.append(True))
    win._cells[2]["thumb"]._label.event_generate("<Button-1>")
    assert win.selected == 2 and focused == [True]
    win.select(3)                                     # selecting by key doesn't steal focus
    assert focused == [True]


def test_keys_move_toggle_and_style_rules_reload(root, setup):
    win = open_window(root, setup, lambda s: (FakeCaptioner(), None))
    win.select(0)
    win.on_key(SimpleNamespace(keysym="Right", widget=win, state=0))
    assert win.selected == 1
    win.on_key(SimpleNamespace(keysym="space", widget=win, state=0))
    assert not setup.items[1].ticked
    assert win.counts_label.cget("text") == f"{N_IMAGES - 2} kept / {N_IMAGES} images"
    item = setup.items[0]
    item.tags, item.sentence = [], "a vintage photo of a woman"
    assert win.composed(item).text == "trig, a photo of a woman"
    style = setup.out / "style_rules.txt"
    style.write_text("vintage => (remove)\nphoto => (remove)\n", encoding="utf-8")
    os.utime(style, (time.time() + 5, time.time() + 5))
    win.reload_rules()
    assert win.composed(item).text == "trig, a of a woman"
