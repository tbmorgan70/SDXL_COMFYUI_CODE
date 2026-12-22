import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

from PIL import Image  # noqa: E402

from sorters.manual_sorter import ManualSorter  # noqa: E402


def _imgs(folder, names):
    for n in names:
        Image.new("RGB", (8, 8)).save(folder / n)


def test_execute_defaults_to_folders_inside_source(tmp_path):
    _imgs(tmp_path, ["a.png"])
    s = ManualSorter(None, tmp_path, ["Keep"])
    s.assign(tmp_path / "a.png", "Keep")
    s.execute()
    assert (tmp_path / "Keep" / "a.png").exists()


def test_execute_into_chosen_output_folder(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out" / "deep"
    src.mkdir()
    _imgs(src, ["a.png", "b.png"])
    s = ManualSorter(None, src, ["Keep"])
    s.assign(src / "a.png", "Keep")
    s.assign(src / "b.png", "Trash")
    s.execute(dest_root=out)
    assert (out / "Keep" / "a.png").exists() and (out / "Trash" / "b.png").exists()
    assert not (src / "Keep").exists()


def test_a_txt_travels_with_its_image(tmp_path):
    _imgs(tmp_path, ["a.png"])
    (tmp_path / "a.txt").write_text("caption")
    (tmp_path / "Keep").mkdir()
    (tmp_path / "Keep" / "a.txt").write_text("someone else's")
    s = ManualSorter(None, tmp_path, ["Keep"])
    s.assign(tmp_path / "a.png", "Keep")
    assert s.execute()["errors"] == []
    assert (tmp_path / "Keep" / "a.txt").read_text() == "someone else's"
    assert (tmp_path / "Keep" / "a_1.png").exists()
    assert (tmp_path / "Keep" / "a_1.txt").read_text() == "caption"
    assert not (tmp_path / "a.txt").exists()


def test_a_txt_shared_by_two_images_goes_with_both(tmp_path):
    _imgs(tmp_path, ["a.png", "a.jpg"])
    (tmp_path / "a.txt").write_text("caption")
    s = ManualSorter(None, tmp_path, ["Keep"])
    s.assign(tmp_path / "a.png", "Trash")
    s.execute()
    assert (tmp_path / "a.txt").exists() and (tmp_path / "Trash" / "a.txt").exists()
    s.assignments = {}
    s.assign(tmp_path / "a.jpg", "Keep")
    s.execute()
    assert (tmp_path / "Keep" / "a.txt").exists() and not (tmp_path / "a.txt").exists()
