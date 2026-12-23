"""Codoh's logo: code brackets with a sound wave between them ("code that listens"), white on
an indigo-to-blue tile.

One drawing behind every bitmap icon: tray icon, executable & Start Menu shortcut icon, and
phone PWA home-screen icons. Coordinates live in a 24-unit box matching `SVG`.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

INDIGO = ((79, 70, 229), (37, 99, 235))  # #4f46e5 top-left to #2563eb bottom-right

STATUS_COLORS: dict[str, tuple[int, int, int]] = {
    "idle": (79, 70, 229),  # #4f46e5 indigo
    "working": (37, 99, 235),  # #2563eb blue
    "waiting": (217, 119, 6),  # #d97706 amber (waiting for approval / answer)
    "error": (220, 38, 38),  # #dc2626 red
}

LEFT_BRACKET = [(6.4, 7.2), (2.4, 12.0), (6.4, 16.8)]
RIGHT_BRACKET = [(17.6, 7.2), (21.6, 12.0), (17.6, 16.8)]
WAVE_X, WAVE_Y, HUMP, RISE = 7.7, 12.0, 4.3, 3.7  # "~" wave centered at x=12, y=12
STROKE_WIDTH = 2.5
WAVE_WIDTH = 2.4

SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-linecap="round" '
    'stroke-linejoin="round" stroke-width="2.5">'
    '<path d="M6.4 7.2 2.4 12l4 4.8"/>'
    '<path d="M17.6 7.2 21.6 12l-4 4.8"/>'
    '<path class="wave" d="M7.7 12q2.15-3.7 4.3 0t4.3 0"/>'
    "</svg>"
)

SCALE = 4  # render 4x and downsample with LANCZOS for smooth anti-aliased edges


def wave_points(steps: int = 16) -> list[tuple[float, float]]:
    """Sample the two quadratic humps of the sound wave in the 24-unit coordinate box."""
    points: list[tuple[float, float]] = []
    for i in range(2):
        x0, bend = WAVE_X + i * HUMP, -RISE if i == 0 else RISE
        for s in range(steps + i):
            t = s / steps
            points.append((x0 + HUMP * t, WAVE_Y + 2 * t * (1 - t) * bend))
    return points


def _stroke(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], width: float, fill):
    """Draw a polyline with round caps and round joins."""
    draw.line(points, fill=fill, width=max(1, round(width)))
    r = width / 2
    for x, y in points:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _gradient(size: int) -> Image.Image:
    down = Image.linear_gradient("L").resize((size, size))
    diagonal = ImageChops.add(down, down.transpose(Image.Transpose.TRANSPOSE), scale=2)
    start, end = (Image.new("RGB", (size, size), c) for c in INDIGO)
    return Image.composite(end, start, diagonal)


def tile(
    size: int,
    color: tuple[int, int, int] | None = None,
    rounded: bool = True,
    glyph: float = 0.72,
) -> Image.Image:
    """Render Codoh's logo as a ``size x size`` RGBA image.

    Uses the indigo-to-blue gradient when ``color`` is None, or a flat RGB ``color`` (e.g. from
    :data:`STATUS_COLORS` for tray status icons). Corners are rounded unless ``rounded`` is False.
    """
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
    for points, width in (
        (LEFT_BRACKET, STROKE_WIDTH),
        (RIGHT_BRACKET, STROKE_WIDTH),
        (wave_points(), WAVE_WIDTH),
    ):
        scaled = [(offset + x * unit, offset + y * unit) for x, y in points]
        _stroke(draw, scaled, width * unit, white)
    return image.resize((size, size), Image.LANCZOS)


def status_tile(status: str = "idle", size: int = 64, rounded: bool = True) -> Image.Image:
    """Convenience helper for tray icons keyed by status name (idle/working/waiting/error)."""
    color = None if status == "idle" else STATUS_COLORS.get(status, STATUS_COLORS["idle"])
    return tile(size, color=color, rounded=rounded)


def save_icon(path: Path) -> Path:
    """Write a multi-resolution Windows .ico file for Codoh at ``path``."""
    from abdoh_core.shortcut import make_icon

    return make_icon(tile, path)
