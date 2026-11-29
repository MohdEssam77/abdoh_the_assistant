"""Abdoh's logo: the letter A with a sound wave for its crossbar, white on a teal tile.

The one drawing behind every bitmap icon: the tray, the .exe and Start Menu icon, and the phone's
home-screen icons. The window, phone page and docs draw the same shape as SVG (`SVG` below).
Coordinates are in a 24-unit box.
"""

from PIL import Image, ImageChops, ImageDraw

TEAL = ((13, 150, 104), (19, 178, 163))  # #0d9668 top left to #13b2a3 bottom right
LEGS = [(3.2, 21.5), (12, 2.5), (20.8, 21.5)]  # the A's two strokes, apex in the middle
LEG_WIDTH = 3.7
WAVE_X, WAVE_Y, HUMP, RISE = 6.6, 15.6, 5.4, 3.8  # crossbar: a "~", one hump up, one down
WAVE_WIDTH = 2.3
SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M3.2 21.5 12 2.5l8.8 19" stroke-width="3.7"/>'
    '<path class="wave" d="M6.6 15.6q2.7-3.8 5.4 0t5.4 0" stroke-width="2.3"/></svg>'
)
SCALE = 4  # drawn bigger, then shrunk: smooth edges


def wave_points(steps: int = 16) -> list[tuple[float, float]]:
    points = []
    for i in range(2):
        x0, bend = WAVE_X + i * HUMP, -RISE if i == 0 else RISE
        for s in range(steps + i):
            t = s / steps  # a quadratic curve whose control point is mid-hump, `bend` away
            points.append((x0 + HUMP * t, WAVE_Y + 2 * t * (1 - t) * bend))
    return points


def _stroke(draw: ImageDraw.ImageDraw, points, width: float, fill) -> None:
    """A polyline with round ends and joins."""
    draw.line(points, fill=fill, width=max(1, round(width)))
    r = width / 2
    for x, y in points:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _gradient(size: int) -> Image.Image:
    down = Image.linear_gradient("L").resize((size, size))  # 0 at the top, 255 at the bottom
    diagonal = ImageChops.add(down, down.transpose(Image.Transpose.TRANSPOSE), scale=2)
    start, end = (Image.new("RGB", (size, size), c) for c in TEAL)
    return Image.composite(end, start, diagonal)


def tile(
    size: int, color: tuple[int, int, int] | None = None, rounded: bool = True, glyph: float = 0.72
) -> Image.Image:
    """The logo as a size x size RGBA image: the teal gradient (or one flat `color`, as the tray
    uses for its status), corners rounded unless `rounded` is False, and the A filling `glyph` of
    the width."""
    big = size * SCALE
    ground = _gradient(big) if color is None else Image.new("RGB", (big, big), color)
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    mask = Image.new("L", (big, big), 0 if rounded else 255)
    if rounded:
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=big / 4, fill=255)
    image.paste(ground, (0, 0), mask)
    unit = big * glyph / 24
    offset = (big - 24 * unit) / 2
    draw = ImageDraw.Draw(image)
    white = (255, 255, 255, 255)
    for points, width in ((LEGS, LEG_WIDTH), (wave_points(), WAVE_WIDTH)):
        scaled = [(offset + x * unit, offset + y * unit) for x, y in points]
        _stroke(draw, scaled, width * unit, white)
    return image.resize((size, size), Image.LANCZOS)
