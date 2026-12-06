import colorsys
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter")))

from PIL import Image  # noqa: E402

from sorters.color_sorter import ColorSorter  # noqa: E402

LIGHT_SKIN = (232, 190, 160)
SHADOW_SKIN = (150, 100, 75)
WHITE = (245, 245, 245)
MID_GRAY = (128, 128, 128)
LIGHT_GRAY = (200, 200, 200)
BLACK = (10, 10, 10)
BLUE = (40, 70, 180)
RED_LINGERIE = (200, 30, 40)
PALE_BLUE_WALL = (200, 215, 245)


def _bands(path, bands, size=100):
    """Save an image made of horizontal bands: [(rgb, fraction), ...]."""
    img = Image.new("RGB", (size, size))
    y = 0
    for i, (rgb, frac) in enumerate(bands):
        h = size - y if i == len(bands) - 1 else round(size * frac)
        img.paste(rgb, (0, y, size, y + h))
        y += h
    img.save(path)
    return str(path)


def _skin(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return ColorSorter.is_skin_pixel(*rgb, h, s, v)


def test_skin_pixel_detects_skin_tones():
    assert _skin(LIGHT_SKIN)
    assert _skin(SHADOW_SKIN)


def test_skin_pixel_rejects_non_skin():
    for rgb in (WHITE, MID_GRAY, BLACK, BLUE, RED_LINGERIE, (40, 160, 60)):
        assert not _skin(rgb), rgb


def test_classic_mode_unchanged_person_in_white_room_is_brown(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.4), (WHITE, 0.6)])
    cat, _ = ColorSorter().classify_image(p)
    assert cat == "Brown"


def test_people_mode_person_in_white_room_is_white(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.25), (SHADOW_SKIN, 0.15), (WHITE, 0.6)])
    cat, breakdown = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "White"
    assert abs(breakdown["Skin"] - 0.40) < 0.02


def test_people_mode_soft_lit_light_room_is_white_not_gray(tmp_path):
    # Walls at ~80% brightness are below the 90% white level per pixel,
    # but a bright neutral room should still read as White.
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.3), ((205, 205, 205), 0.7)])
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "White"


def test_people_mode_person_in_gray_room_is_gray(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.3), (MID_GRAY, 0.7)])
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "Gray"


def test_people_mode_close_up_in_black_outfit_is_black(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.5), (BLACK, 0.12), (LIGHT_GRAY, 0.38)])
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "Black"


def test_people_mode_full_body_small_black_outfit_stays_white(tmp_path):
    # Little skin in frame = full-body shot: the room decides.
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.2), (BLACK, 0.12), (WHITE, 0.68)])
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "White"


def test_people_mode_blue_sofa_is_blue(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.35), (BLUE, 0.4), (WHITE, 0.25)])
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "Blue"


def test_people_mode_red_lingerie_is_not_treated_as_skin(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.3), (RED_LINGERIE, 0.25), (WHITE, 0.45)])
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "Red"


def test_people_mode_pale_tinted_wall_is_white_not_blue(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.3), (PALE_BLUE_WALL, 0.7)])
    assert ColorSorter().classify_image(p)[0] == "Blue"  # classic mode
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "White"


def test_people_mode_mostly_skin_falls_back_to_classic(tmp_path):
    p = _bands(tmp_path / "a.png", [(LIGHT_SKIN, 0.95), (WHITE, 0.05)])
    cat, _ = ColorSorter().classify_image(p, people_mode=True)
    assert cat == "Brown"


def test_sort_by_color_people_mode_end_to_end(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    _bands(src / "room.png", [(LIGHT_SKIN, 0.4), (WHITE, 0.6)])
    _bands(src / "sofa.png", [(LIGHT_SKIN, 0.35), (BLUE, 0.4), (WHITE, 0.25)])
    assert ColorSorter().sort_by_color(str(src), str(out), people_mode=True)
    assert (out / "White" / "room.png").exists()
    assert (out / "Blue" / "sofa.png").exists()
    info = (out / "White" / "color_info.txt").read_text()
    assert "People Mode: True" in info
