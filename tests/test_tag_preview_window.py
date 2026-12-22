import gc
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

import customtkinter as ctk  # noqa: E402
from PIL import Image  # noqa: E402

import tag_preview_window  # noqa: E402
from core.image_index import ImageIndex  # noqa: E402
from sorters.tag_sorter import GROUPS, UNSURE, NotEnoughSpace, SortResult  # noqa: E402
from tag_preview_window import TagPreviewWindow  # noqa: E402

# file name -> its tags. At 35%: Close-up 1, Full Body 2, Unsure 2 (one of them untagged)
TAGS = {"a.png": [("full body", 0.9)], "b.png": [("full body", 0.5)], "c.png": [("close-up", 0.8)],
        "d.png": [("portrait", 0.2)], "e.png": None}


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


@pytest.fixture
def lib(tmp_path):
    folder = tmp_path / "lib"
    folder.mkdir()
    for i, name in enumerate(TAGS):
        Image.new("RGB", (60, 90), (i * 40, 0, 0)).save(folder / name)
    index = ImageIndex(tmp_path / "idx.db")
    index.scan([str(folder)], workers=1)
    rows = sorted(index.rows([str(folder)]), key=lambda r: r.path)
    tags = {r.pixel_sha256: TAGS[Path(r.path).name] for r in rows if TAGS[Path(r.path).name]}
    yield SimpleNamespace(folder=folder, out=tmp_path / "out", index=index, rows=rows, tags=tags)
    index.close()


@pytest.fixture
def make(root, lib):
    made = []

    def build(move=False, group="Framing"):
        logs, triaged = [], []
        w = TagPreviewWindow(root, lib.index, list(lib.rows), lib.tags, GROUPS[group], str(lib.out), move,
                             logs.append, lambda folder, names: triaged.append((folder, names)))
        w.logs, w.triaged = logs, triaged
        made.append(w)
        pump(root, lambda: False, timeout=0.2)
        return w
    yield build
    for w in made:
        if w.winfo_exists():
            w.destroy()
    root.update()
    gc.collect()


def written(lib):
    return sorted(p.relative_to(lib.out).as_posix() for p in lib.out.rglob("*.png"))


def run(root, w):
    w.start(confirm=False)
    assert pump(root, lambda: not w.busy())


def test_lists_folders_with_counts(make):
    assert make().counts == [("Close-up", 1), ("Full Body", 2), (UNSURE, 2)]


def test_thumbnails_load_with_their_tag_and_score(root, make):
    w = make()
    w.select("Full Body")
    assert w.captions == ["full body 90%", "full body 50%"]
    assert pump(root, lambda: all(label.cget("text") == "" for label in w.thumb_labels.values()))
    w.select(UNSURE)
    assert w.captions == ["portrait? 20%", "no matching tag"]


def test_certainty_refiles_at_once(make):
    w = make()
    w.set_certainty(0.15)
    assert w.counts == [("Close-up", 1), ("Portrait", 1), ("Full Body", 2), (UNSURE, 1)]
    w.set_certainty(0.60)
    assert w.counts == [("Close-up", 1), ("Full Body", 1), (UNSURE, 3)]


def test_dragging_the_slider_refiles_shortly_after(root, make):
    w = make()
    for v in (0.3, 0.2, 0.15):
        w.on_slider(v)
    assert w.certainty == 0.35                      # not on every pixel of the drag
    assert pump(root, lambda: w.certainty == 0.15, timeout=2)


def test_ticks_survive_a_certainty_change(make):
    w = make()
    w.toggle("Full Body")
    w.set_certainty(0.15)
    assert w.ticked["Full Body"] is False and w.ticked["Portrait"] is True


def test_unsure_starts_ticked_only_when_copying(make):
    assert make(move=False).ticked[UNSURE] is True
    assert make(move=True).ticked[UNSURE] is False


def test_button_names_the_action_and_count(make):
    copy, move = make(move=False), make(move=True)
    assert copy.start_btn.cget("text") == "Copy 5 images"
    assert move.start_btn.cget("text") == "Move 3 images"
    move.toggle("Full Body")
    assert move.start_btn.cget("text") == "Move 1 image"
    move.toggle("Close-up")
    assert move.start_btn.cget("state") == "disabled"


def test_shape_hides_the_certainty_slider(make):
    assert make().slider_row.winfo_manager() == "pack"
    w = make(group="Shape")
    assert w.slider_row.winfo_manager() == "" and w.counts == [("Portrait", 5)]


def test_selected_folder_that_empties_falls_back_to_the_first(make):
    w = make()
    w.set_certainty(0.15)
    w.select("Portrait")
    w.set_certainty(0.35)
    assert w.selected == "Close-up"


def test_pages(make, monkeypatch):
    monkeypatch.setattr(TagPreviewWindow, "PAGE_SIZE", 2)
    w = make(group="Shape")
    names = lambda: [Path(a.row.path).name for a in w.page_items()]     # noqa: E731
    assert names() == ["a.png", "b.png"]
    w.change_page(1)
    w.change_page(1)
    w.change_page(1)                                # past the end: stays on the last page
    assert names() == ["e.png"]


def test_start_writes_only_ticked_folders(root, lib, make):
    w = make()
    w.toggle(UNSURE)
    run(root, w)
    assert written(lib) == ["Close-up/c.png", "Full Body/a.png", "Full Body/b.png"]
    assert "Copied 3 images" in w.status_label.cget("text")
    assert any("Copied 3 images" in line for line in w.logs)


def test_declining_the_confirmation_writes_nothing(root, lib, make, monkeypatch):
    asked = []
    monkeypatch.setattr(tag_preview_window.messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text))     # None = No
    w = make(move=True)
    w.start()
    assert "Move 3 images" in asked[0] and str(lib.out) in asked[0]
    assert not w.busy() and not lib.out.exists()


def test_moved_files_leave_the_index_and_the_preview(root, lib, make):
    w = make(move=True)
    run(root, w)
    assert [Path(r.path).name for r in lib.index.rows([str(lib.folder)])] == ["d.png", "e.png"]
    assert w.counts == [(UNSURE, 2)]
    assert sorted(p.name for p in lib.folder.iterdir()) == ["d.png", "e.png"]


def test_not_enough_space_says_so(root, lib, make, monkeypatch):
    shown = []
    monkeypatch.setattr(tag_preview_window.messagebox, "showerror", lambda t, m, **k: shown.append(m))

    def full(*a, **k):
        raise NotEnoughSpace(12_300_000_000, 4_500_000_000)
    monkeypatch.setattr(tag_preview_window, "write_sort", full)
    run(root, make())
    assert "12.3 GB" in shown[0] and "4.5 GB" in shown[0]


def test_an_unexpected_error_does_not_leave_the_window_stuck(root, make, monkeypatch):
    shown = []
    monkeypatch.setattr(tag_preview_window.messagebox, "showerror", lambda t, m, **k: shown.append(m))

    def broken(*a, **k):
        raise PermissionError("tag_sort_log.csv is open")
    monkeypatch.setattr(tag_preview_window, "write_sort", broken)
    w = make()
    run(root, w)
    assert "tag_sort_log.csv is open" in shown[0] and w.start_btn.cget("state") == "normal"


def test_failed_files_are_listed_in_the_log(root, lib, make):
    w = make()
    os.remove(lib.folder / "a.png")
    run(root, w)
    assert "1 failed" in w.status_label.cget("text")
    assert any("a.png" in line for line in w.logs)


def test_triage_button_appears_only_when_unsure_was_written(root, lib, make):
    w = make()
    assert w.triage_btn.winfo_manager() == ""
    run(root, w)
    assert w.triage_btn.winfo_manager() == "pack"
    w.triage_btn.invoke()
    assert w.triaged == [(str(lib.out / UNSURE), ["Full Body", "Close-up"])]

    moved = make(move=True)
    run(root, moved)
    assert moved.triage_btn.winfo_manager() == ""


def test_closing_while_writing_stops_and_waits(root, make, monkeypatch):
    released, stopped = threading.Event(), []
    real = tag_preview_window.write_sort

    def slow(assignments, output, move, progress=None, cancel=None, logger=None):
        released.wait(5)
        stopped.append(cancel())
        return real([], output, move)
    monkeypatch.setattr(tag_preview_window, "write_sort", slow)
    w = make()
    w.start(confirm=False)
    w._on_close()
    root.update()
    assert w.winfo_exists()                         # still finishing the current file
    released.set()
    assert pump(root, lambda: not w.winfo_exists())
    assert stopped == [True]


def test_an_error_midway_says_what_was_done(root, lib, make, monkeypatch):
    shown = []
    monkeypatch.setattr(tag_preview_window.messagebox, "showerror", lambda t, m, **k: shown.append(m))

    def partly(assignments, output, move, **k):
        first = assignments[0]
        return SortResult(done={first.folder: 1}, moved_paths=[first.row.path], error="disk is full")
    monkeypatch.setattr(tag_preview_window, "write_sort", partly)
    w = make(move=True)
    run(root, w)
    assert "disk is full" in shown[0] and "Moved 1 image" in shown[0]
    assert len(w.rows) == 4 and len(lib.index.rows([str(lib.folder)])) == 4


def test_left_behind_txt_files_are_mentioned(root, make, monkeypatch):
    monkeypatch.setattr(tag_preview_window, "write_sort", lambda a, o, m, **k: SortResult(
        done={"Full Body": 2}, warnings=[(a[0].row.path, "notes are open")]))
    w = make()
    run(root, w)
    assert "1 .txt file not copied" in w.status_label.cget("text")
    assert any("notes are open" in line for line in w.logs)
