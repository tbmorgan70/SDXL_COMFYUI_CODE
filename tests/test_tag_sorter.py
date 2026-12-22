import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

from core.captioner import WD_DIR, wd_present  # noqa: E402
from core.image_index import ImageRow  # noqa: E402
from sorters.tag_sorter import (  # noqa: E402
    GROUPS, UNSURE, assign, eligible_rows, folder_counts,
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
