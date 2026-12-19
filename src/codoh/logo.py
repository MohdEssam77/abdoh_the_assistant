"""Codoh's logo: white `</>` code glyph on an indigo-to-blue tile.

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

LEFT_CHEVRON = [(8.4, 7.2), (3.2, 12.0), (8.4, 16.8)]
SLASH = [(14.2, 5.4), (9.8, 18.6)]
RIGHT_CHEVRON = [(15.6, 7.2), (20.8, 12.0), (15.6, 16.8)]
STROKE_WIDTH = 2.5

SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-linecap="round" '
    'stroke-linejoin="round" stroke-width="2.5">'
    '<path d="M8.4 7.2 3.2 12l5.2 4.8"/>'
    '<path d="M14.2 5.4 9.8 18.6"/>'
    '<path d="M15.6 7.2 20.8 12l-5.2 4.8"/>'
    "</svg>"
)

SCALE = 4  # render 4x and downsample with LANCZOS for smooth anti-aliased edges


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
    for points in (LEFT_CHEVRON, SLASH, RIGHT_CHEVRON):
        scaled = [(offset + x * unit, offset + y * unit) for x, y in points]
        _stroke(draw, scaled, STROKE_WIDTH * unit, white)
    return image.resize((size, size), Image.LANCZOS)


def status_tile(status: str = "idle", size: int = 64, rounded: bool = True) -> Image.Image:
    """Convenience helper for tray icons keyed by status name (idle/working/waiting/error)."""
    color = None if status == "idle" else STATUS_COLORS.get(status, STATUS_COLORS["idle"])
    return tile(size, color=color, rounded=rounded)


def save_icon(path: Path) -> Path:
    """Write a multi-resolution Windows .ico file for Codoh at ``path``."""
    from abdoh_core.shortcut import make_icon

    return make_icon(tile, path)
