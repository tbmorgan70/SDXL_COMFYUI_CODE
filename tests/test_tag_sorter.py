import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

from PIL import Image  # noqa: E402

from core.captioner import WD_DIR, wd_present  # noqa: E402
from core.image_index import ImageIndex, ImageRow  # noqa: E402
from sorters.tag_sorter import (  # noqa: E402
    GROUPS, TAG_MODEL, UNSURE, assign, eligible_rows, folder_counts, tag_missing,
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
