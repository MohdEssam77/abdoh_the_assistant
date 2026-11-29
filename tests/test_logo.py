from pathlib import Path

from abdoh import logo

ROOT = Path(__file__).resolve().parents[1]


def test_tile_is_the_teal_gradient_with_a_white_a():
    img = logo.tile(64)
    assert img.size == (64, 64) and img.mode == "RGBA"
    assert img.getpixel((0, 0))[3] == 0  # rounded corner
    top_left, bottom_right = img.getpixel((14, 4))[:3], img.getpixel((50, 60))[:3]
    assert top_left[1] < bottom_right[1]  # greener top left, tealer bottom right
    assert img.getpixel((32, 16))[:3] == (255, 255, 255)  # the top of the A


def test_square_tile_for_the_phone():
    img = logo.tile(32, rounded=False)
    assert img.getpixel((0, 0))[3] == 255


def test_flat_color_for_the_tray():
    assert logo.tile(64, (40, 110, 220)).getpixel((32, 6))[:3] == (40, 110, 220)


def test_web_pages_draw_the_same_logo():
    for page in [
        "src/abdoh/ui/web/app.js",
        "src/abdoh/ui/web/index.html",
        "src/abdoh/phone/web/index.html",
        "docs/index.html",
    ]:
        assert logo.SVG in (ROOT / page).read_text(encoding="utf-8"), page
