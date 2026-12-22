import csv
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

from PIL import Image  # noqa: E402

from core.captioner import WD_DIR, wd_present  # noqa: E402
from core.image_index import ImageIndex, ImageRow  # noqa: E402
from sorters.tag_sorter import (  # noqa: E402
    GROUPS, LOG_NAME, TAG_MODEL, UNSURE, Assignment, NotEnoughSpace, assign, eligible_rows,
    folder_counts, tag_missing, write_sort,
)


def row(path=r"C:\s\a.png", width=100, height=150, pixel="p1", sha="f1"):
    return ImageRow(path=path, root=r"C:\s", size=1, mtime=1.0, width=width, height=height,
                    file_sha256=sha, pixel_sha256=pixel, dhash=0, has_meta=False, parameters=None)


def one(tags, group="Framing", certainty=0.35):
    return assign([row()], {"p1": tags}, GROUPS[group], certainty)[0]


# ---------------------------------------------------------------- choosing a folder

def test_strongest_folder_wins():
    a = one([("upper body", 0.41), ("full body", 0.52)])
    assert (a.folder, a.tag, a.score) == ("Full Body", "full body", 0.52)


def test_a_tie_goes_to_the_earlier_folder():
    assert one([("portrait", 0.5), ("close-up", 0.5)]).folder == "Close-up"


def test_below_certainty_is_unsure_but_keeps_its_best_guess():
    tags = [("full body", 0.34)]
    unsure = one(tags, certainty=0.35)
    assert (unsure.folder, unsure.tag, unsure.score) == (UNSURE, "full body", 0.34)
    assert one(tags, certainty=0.34).folder == "Full Body"


def test_untagged_and_unrelated_tags_are_unsure():
    untagged = assign([row()], {}, GROUPS["Framing"], 0.15)[0]
    assert (untagged.folder, untagged.tag, untagged.score) == (UNSURE, "", None)
    assert one([("lips", 0.9)]).folder == UNSURE


def test_several_tags_can_mean_one_folder():
    assert one([("white background", 0.6)], "Setting").folder == "Plain Background"
    assert one([("on back", 0.6)], "Pose").folder == "Lying"
    assert one([("aqua hair", 0.6)], "Hair Color").folder == "Blue"


@pytest.mark.parametrize("width,height,folder", [
    (100, 105, "Square"), (105, 100, "Square"), (100, 106, "Portrait"), (106, 100, "Landscape")])
def test_shape(width, height, folder):
    assert assign([row(width=width, height=height)], {}, GROUPS["Shape"], 0.6)[0].folder == folder


@pytest.mark.parametrize("pixels,folder", [
    (849_999, "Small"), (850_000, "Medium"), (2_000_000, "Medium"), (2_000_001, "Large")])
def test_size_never_uses_unsure(pixels, folder):
    assert assign([row(width=pixels, height=1)], {}, GROUPS["Size"], 0.6)[0].folder == folder


def test_only_shape_and_size_work_without_tags():
    assert [n for n, g in GROUPS.items() if not g.needs_tags] == ["Shape", "Size"]


def test_counts_follow_group_order_with_unsure_last():
    rows = [row(pixel=p) for p in ("a", "b", "c", "d")]
    tags = {"b": [("full body", 0.9)], "c": [("close-up", 0.9)], "d": [("full body", 0.8)]}
    got = folder_counts(assign(rows, tags, GROUPS["Framing"], 0.35), GROUPS["Framing"])
    assert got == [("Close-up", 1), ("Full Body", 2), (UNSURE, 1)]


@pytest.mark.skipif(not wd_present(), reason="WD tagger not downloaded")
def test_every_tag_exists_in_the_wd_vocabulary():
    with open(WD_DIR / "selected_tags.csv", newline="", encoding="utf-8") as f:
        known = {r["name"].replace("_", " ") for r in csv.DictReader(f) if r["category"] == "0"}
    used = {t for g in GROUPS.values() for _folder, tags in g.folders for t in tags}
    assert used - known == set()


# ---------------------------------------------------------------- what gets sorted

def kept(paths, source, output):
    return [r.path for r in eligible_rows([row(path=p) for p in paths], source, output)]


def test_earlier_output_is_not_sorted_again():
    paths = [r"C:\s\a.png", r"C:\s\tag_sorted\Full Body\x.png", r"C:\s\deep\Tag_Sorted\y.png"]
    assert kept(paths, r"C:\s", r"C:\out") == [r"C:\s\a.png"]


def test_custom_output_inside_source_is_left_out():
    paths = [r"C:\s\a.png", r"C:\s\picked\b.png", r"C:\s\picked2\c.png"]
    assert kept(paths, r"C:\s", r"c:\S\Picked") == [r"C:\s\a.png", r"C:\s\picked2\c.png"]


def test_source_inside_output_is_still_sorted():
    assert kept([r"C:\out\s\a.png"], r"C:\out\s", r"C:\out") == [r"C:\out\s\a.png"]


def test_a_source_that_is_itself_earlier_output_is_sorted():
    path = r"C:\x\tag_sorted\Unsure\a.png"
    assert kept([path], r"C:\x\tag_sorted\Unsure", r"C:\out") == [path]


# ---------------------------------------------------------------- tagging

class FakeTagger:
    def __init__(self, on_gpu=True, fail=()):
        self.on_gpu, self.fail, self.calls, self.closed = on_gpu, fail, 0, False

    def tags(self, img):
        self.calls += 1
        if self.calls in self.fail:
            raise RuntimeError("model choked")
        return [("full body", 0.2)]

    def close(self):
        self.closed = True


@pytest.fixture
def index(tmp_path):
    idx = ImageIndex(tmp_path / "idx.db")
    yield idx
    idx.close()


def picture(folder, name, color, size=(40, 60)):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    Image.new("RGB", size, color).save(path)
    return path


def scan(index, folder):
    index.scan([str(folder)], workers=1)
    return sorted(index.rows([str(folder)]), key=lambda r: r.path)


@pytest.fixture
def five(index, tmp_path):
    for i in range(5):
        picture(tmp_path / "lib", f"{i}.png", (i * 40, 0, 0))
    return scan(index, tmp_path / "lib")


def test_identical_pictures_are_tagged_once(index, tmp_path):
    picture(tmp_path / "lib", "a.png", "red")
    picture(tmp_path / "lib", "b.png", "red")
    tagger = FakeTagger()
    stats = tag_missing(index, scan(index, tmp_path / "lib"), lambda: tagger)
    assert (tagger.calls, stats.tagged, stats.cached) == (1, 1, 0)


def test_cached_pictures_do_not_load_the_model(index, five):
    tag_missing(index, five, FakeTagger)

    def no_model():
        raise AssertionError("model loaded")
    stats = tag_missing(index, five, no_model)
    assert (stats.cached, stats.tagged, stats.on_gpu) == (5, 0, None)


def test_a_picture_with_no_tags_found_is_not_tagged_again(index, five):
    class Nothing(FakeTagger):
        def tags(self, img):
            return []
    tag_missing(index, five, Nothing)
    assert tag_missing(index, five, FakeTagger).cached == 5


def test_one_bad_picture_does_not_stop_the_run(index, five):
    os.remove(five[0].path)
    stats = tag_missing(index, five, lambda: FakeTagger(fail=(1,)))
    assert [p for p, _why in stats.failed] == [five[0].path, five[1].path]
    assert "model choked" in stats.failed[1][1]
    assert stats.tagged == 3
    assert len(index.tags_for([r.pixel_sha256 for r in five], TAG_MODEL)) == 3


def test_stop_keeps_finished_tags_and_a_rerun_continues(index, five):
    seen = []
    first = tag_missing(index, five, FakeTagger, progress=lambda d, t, n: seen.append((d, t)),
                        cancel=lambda: len(seen) >= 2)
    assert first.cancelled and first.tagged == 2 and seen == [(1, 5), (2, 5)]
    again = tag_missing(index, five, FakeTagger)
    assert (again.cached, again.tagged, again.cancelled) == (2, 3, False)


def test_model_is_closed_after_success_stop_and_error(index, five):
    done, stopped, broken = FakeTagger(), FakeTagger(), FakeTagger()

    def explode(_done, _total, _name):
        raise RuntimeError("window went away")
    tag_missing(index, five[:1], lambda: done)
    tag_missing(index, five[1:], lambda: stopped, cancel=lambda: stopped.calls >= 1)
    with pytest.raises(RuntimeError):
        tag_missing(index, five[2:], lambda: broken, progress=explode)
    assert (done.closed, stopped.closed, broken.closed) == (True, True, True)


def test_reports_which_processor_it_runs_on_once(index, five):
    heard = []
    stats = tag_missing(index, five, lambda: FakeTagger(on_gpu=False), on_loaded=heard.append)
    assert heard == [False] and stats.on_gpu is False


def test_dataset_builder_tags_are_untouched(index, five):
    index.put_tags(five[0].pixel_sha256, "wd-eva02-large-v3@0.35", [("hat", 0.8)])
    assert tag_missing(index, five, FakeTagger).tagged == 5
    assert index.get_tags(five[0].pixel_sha256, "wd-eva02-large-v3@0.35") == [("hat", 0.8)]


# ---------------------------------------------------------------- writing

def put(index, folder, folder_name="Full Body"):
    """Scan `folder` and send everything in it to one output folder."""
    return [Assignment(r, folder_name, "full body", 0.52) for r in scan(index, folder)]


def tree(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_copy_keeps_sources_and_brings_the_txt(index, tmp_path):
    src = picture(tmp_path / "lib", "a.png", "red")
    src.with_suffix(".txt").write_text("notes")
    result = write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=False)
    assert result.done == {"Full Body": 1} and result.moved_paths == []
    assert tree(tmp_path / "out") == ["Full Body/a.png", "Full Body/a.txt", LOG_NAME]
    assert src.exists() and src.with_suffix(".txt").exists()


def test_move_removes_sources_and_lists_moved_paths(index, tmp_path):
    src = picture(tmp_path / "lib", "a.png", "red")
    result = write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=True)
    assert result.moved_paths == [str(src)] and not src.exists()
    assert (tmp_path / "out" / "Full Body" / "a.png").exists()


@pytest.fixture
def twins(tmp_path):
    """Two different pictures that share a file name, each with its own notes."""
    for sub, color in (("a", "red"), ("b", "blue")):
        picture(tmp_path / "lib" / sub, "x.png", color).with_suffix(".txt").write_text(color)
    return tmp_path / "lib"


@pytest.mark.parametrize("move", [False, True])
def test_same_name_different_picture_keeps_both(index, tmp_path, twins, move):
    write_sort(put(index, twins), str(tmp_path / "out"), move=move)
    out = tmp_path / "out" / "Full Body"
    assert tree(out) == ["x.png", "x.txt", "x_2.png", "x_2.txt"]
    for name, color in (("x", (255, 0, 0)), ("x_2", (0, 0, 255))):
        with Image.open(out / f"{name}.png") as img:
            assert img.getpixel((0, 0)) == color
    assert [(out / f"{n}.txt").read_text() for n in ("x", "x_2")] == ["red", "blue"]


def test_a_lone_txt_in_the_output_is_not_overwritten(index, tmp_path):
    out = tmp_path / "out" / "Full Body"
    out.mkdir(parents=True)
    (out / "a.txt").write_text("mine")
    picture(tmp_path / "lib", "a.png", "red").with_suffix(".txt").write_text("theirs")
    write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=False)
    assert tree(out) == ["a.txt", "a_2.png", "a_2.txt"] and (out / "a.txt").read_text() == "mine"


def test_copying_again_adds_nothing(index, tmp_path, twins):
    out = str(tmp_path / "out")
    write_sort(put(index, twins), out, move=False)
    before = tree(tmp_path / "out")
    again = write_sort(put(index, twins), out, move=False)
    assert again.already_there == 2 and again.done == {}
    assert tree(tmp_path / "out") == before


def test_moving_an_identical_file_keeps_both(index, tmp_path):
    picture(tmp_path / "lib" / "a", "x.png", "red")
    picture(tmp_path / "lib" / "b", "x.png", "red")
    result = write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=True)
    assert result.already_there == 0
    assert tree(tmp_path / "out" / "Full Body") == ["x.png", "x_2.png"]


def test_a_vanished_file_is_reported_and_the_rest_continue(index, five, tmp_path):
    plan = [Assignment(r, "Full Body", "full body", 0.5) for r in five]
    os.remove(five[1].path)
    result = write_sort(plan, str(tmp_path / "out"), move=False)
    assert [p for p, _why in result.failed] == [five[1].path] and result.failed[0][1]
    assert result.done == {"Full Body": 4}


def test_a_failed_copy_leaves_no_half_file(index, five, tmp_path, monkeypatch):
    def half(src, dst, **k):
        with open(dst, "wb") as f:
            f.write(b"half")
        raise OSError("disk went away")
    monkeypatch.setattr("core.file_operations.shutil.copy2", half)
    result = write_sort([Assignment(five[0], "Full Body", "", None)], str(tmp_path / "out"), move=False)
    assert "disk went away" in result.failed[0][1]
    assert tree(tmp_path / "out") == [LOG_NAME] and os.path.exists(five[0].path)


def test_copy_refuses_when_it_will_not_fit(index, five, tmp_path, monkeypatch):
    plan = [Assignment(r, "Full Body", "", None) for r in five]
    monkeypatch.setattr("sorters.tag_sorter.shutil.disk_usage", lambda p: SimpleNamespace(free=10))
    with pytest.raises(NotEnoughSpace) as e:
        write_sort(plan, str(tmp_path / "out"), move=False)
    assert (e.value.needed, e.value.free) == (sum(r.size for r in five), 10)
    assert not (tmp_path / "out").exists()


def test_a_repeat_copy_on_a_full_disk_is_fine(index, five, tmp_path, monkeypatch):
    plan = [Assignment(r, "Full Body", "", None) for r in five]
    write_sort(plan, str(tmp_path / "out"), move=False)
    monkeypatch.setattr("sorters.tag_sorter.shutil.disk_usage", lambda p: SimpleNamespace(free=10))
    assert write_sort(plan, str(tmp_path / "out"), move=False).already_there == 5


def test_stop_leaves_the_rest_in_place(index, five, tmp_path):
    seen = []
    result = write_sort([Assignment(r, "Full Body", "", None) for r in five], str(tmp_path / "out"),
                        move=True, progress=lambda d, t, n: seen.append((d, t)),
                        cancel=lambda: len(seen) >= 2)
    assert result.cancelled and seen == [(1, 5), (2, 5)]
    assert [os.path.exists(r.path) for r in five] == [False, False, True, True, True]


def test_log_lists_every_file_across_runs(index, tmp_path):
    src = picture(tmp_path / "lib", "a.png", "red")
    write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=False)
    write_sort(put(index, tmp_path / "lib", "Portrait"), str(tmp_path / "out"), move=True)
    with open(tmp_path / "out" / LOG_NAME, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == ["time", "action", "source", "destination", "folder", "tag", "score"]
    assert [(r["action"], r["folder"]) for r in rows] == [("copied", "Full Body"), ("moved", "Portrait")]
    assert rows[1]["source"] == str(src)
    assert rows[1]["destination"] == str(tmp_path / "out" / "Portrait" / "a.png")
    assert (rows[0]["tag"], rows[0]["score"]) == ("full body", "0.52")


def test_nothing_moves_when_the_log_cannot_be_written(index, five, tmp_path):
    (tmp_path / "out" / LOG_NAME).mkdir(parents=True)       # stands in for "open in Excel"
    with pytest.raises(OSError):
        write_sort([Assignment(r, "Full Body", "", None) for r in five], str(tmp_path / "out"), move=True)
    assert all(os.path.exists(r.path) for r in five)


# ---------------------------------------------------------------- review findings

def junction(link, target):
    import _winapi
    _winapi.CreateJunction(str(target), str(link))
    return link


@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows feature")
def test_earlier_output_is_recognised_through_a_junction(index, tmp_path):
    lib = tmp_path / "a_library_with_quite_a_long_name"
    for sub in ("", "tag_sorted/Full Body", "picked/Full Body"):
        picture(lib / sub, "x.png", "red")
    link = junction(tmp_path / "l", lib)
    rows = scan(index, link)
    assert len(rows) == 3
    assert [r.path for r in eligible_rows(rows, str(link), str(link / "picked"))] == [str(lib / "x.png")]


def refuse_rename(*a, **k):
    raise OSError("different drive")


def test_a_read_only_file_on_another_drive_does_not_stop_the_run(index, five, tmp_path, monkeypatch):
    monkeypatch.setattr("core.file_operations.shutil.os.rename", refuse_rename)
    os.chmod(five[1].path, 0o444)
    try:
        result = write_sort([Assignment(r, "Full Body", "", None) for r in five], str(tmp_path / "out"), move=True)
        assert [p for p, _why in result.failed] == [five[1].path] and result.done == {"Full Body": 4}
        assert os.path.exists(five[1].path)
        assert not (tmp_path / "out" / "Full Body" / os.path.basename(five[1].path)).exists()
    finally:
        os.chmod(five[1].path, 0o666)


def test_a_partial_copy_that_cannot_be_removed_is_named(index, five, tmp_path, monkeypatch):
    def half(src, dst, **k):
        with open(dst, "wb") as f:
            f.write(b"half")
        raise OSError("disk went away")

    def held(self, *a, **k):
        raise PermissionError("in use")
    monkeypatch.setattr("core.file_operations.shutil.copy2", half)
    monkeypatch.setattr("sorters.tag_sorter.Path.unlink", held)
    result = write_sort([Assignment(r, "Full Body", "", None) for r in five[:2]], str(tmp_path / "out"), move=False)
    assert len(result.failed) == 2
    assert "disk went away" in result.failed[0][1] and "incomplete copy" in result.failed[0][1]
    assert str(tmp_path / "out" / "Full Body") in result.failed[0][1]


def test_an_error_midway_still_returns_what_was_done(index, five, tmp_path):
    def progress(done, _total, _name):
        if done == 2:
            raise OSError("no space for the log")
    result = write_sort([Assignment(r, "Full Body", "", None) for r in five], str(tmp_path / "out"),
                        move=True, progress=progress)
    assert "no space for the log" in result.error
    assert result.moved_paths == [r.path for r in five[:2]] and result.done == {"Full Body": 2}
    assert [os.path.exists(r.path) for r in five] == [False, False, True, True, True]


def test_a_txt_that_cannot_travel_is_a_warning(index, tmp_path, monkeypatch):
    src = picture(tmp_path / "lib", "a.png", "red")
    src.with_suffix(".txt").write_text("notes")
    import shutil
    real = shutil.move

    def move(a, b, *rest, **k):
        if str(a).endswith(".txt"):
            raise PermissionError("notes are open")
        return real(a, b, *rest, **k)
    monkeypatch.setattr("core.file_operations.shutil.move", move)
    result = write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=True)
    assert result.done == {"Full Body": 1} and result.failed == []
    assert result.warnings[0][0] == str(src) and "notes are open" in result.warnings[0][1]


def test_copying_again_brings_a_txt_that_was_missing(index, tmp_path):
    src = picture(tmp_path / "lib", "a.png", "red")
    write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=False)
    src.with_suffix(".txt").write_text("notes")
    assert write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=False).already_there == 1
    copied = tmp_path / "out" / "Full Body" / "a.txt"
    assert copied.read_text() == "notes"
    copied.write_text("edited by hand")
    write_sort(put(index, tmp_path / "lib"), str(tmp_path / "out"), move=False)
    assert copied.read_text() == "edited by hand"


@pytest.mark.parametrize("move", [False, True])
def test_a_file_already_in_its_folder_stays_put(index, tmp_path, move):
    src = picture(tmp_path / "out" / "Full Body", "a.png", "red")
    src.with_suffix(".txt").write_text("notes")
    result = write_sort(put(index, src.parent), str(tmp_path / "out"), move=move)
    assert result.already_there == 1 and result.moved_paths == []
    assert tree(src.parent) == ["a.png", "a.txt"]
