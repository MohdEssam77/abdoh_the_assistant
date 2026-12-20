"""Codoh's logo: code brackets joined by the wave from the A of Abdoh's logo, white on an
indigo-to-blue tile.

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

LEFT_BRACKET = [(6.2, 5.6), (2.0, 12.0), (6.2, 18.4)]
RIGHT_BRACKET = [(17.8, 5.6), (22.0, 12.0), (17.8, 18.4)]
# The wave, from one bracket's point to the other's: cubic curves (start, two controls, end).
WAVE = [
    ((2.0, 12.0), (6.5, 12.0), (6.6, 8.6), (8.8, 8.6)),
    ((8.8, 8.6), (11.0, 8.6), (11.0, 10.6), (12.0, 12.0)),
    ((12.0, 12.0), (13.0, 13.4), (13.0, 15.4), (15.2, 15.4)),
    ((15.2, 15.4), (17.4, 15.4), (17.5, 12.0), (22.0, 12.0)),
]
STROKE_WIDTH = 2.2

SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-linecap="round" '
    'stroke-linejoin="round" stroke-width="2.2">'
    '<path d="M6.2 5.6 2 12l4.2 6.4"/>'
    '<path d="M17.8 5.6 22 12l-4.2 6.4"/>'
    '<path d="M2 12C6.5 12 6.6 8.6 8.8 8.6S11 10.6 12 12s1 3.4 3.2 3.4S17.5 12 22 12"/>'
    "</svg>"
)

SCALE = 4  # render 4x and downsample with LANCZOS for smooth anti-aliased edges


def _stroke(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], width: float, fill):
    """Draw a polyline with round caps and round joins."""
    draw.line(points, fill=fill, width=max(1, round(width)))
    r = width / 2
    for x, y in points:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _wave_points(steps: int = 24) -> list[tuple[float, float]]:
    points = [WAVE[0][0]]
    for a, b, c, d in WAVE:
        for i in range(1, steps + 1):
            t, u = i / steps, 1 - i / steps
            weights = (u**3, 3 * u * u * t, 3 * u * t * t, t**3)
            points.append(
                tuple(
                    sum(w * p[axis] for w, p in zip(weights, (a, b, c, d), strict=True))
                    for axis in (0, 1)
                )
            )
    return points


def _gradient(size: int) -> Image.Image:
    down = Image.linear_gradient("L").resize((size, size))
    diagonal = ImageChops.add(down, down.transpose(Image.Transpose.TRANSPOSE), scale=2)
    start, end = (Image.new("RGB", (size, size), c) for c in INDIGO)
    return Image.composite(end, start, diagonal)


def tile(
    size: int,
    color: tuple[int, int, int] | None = None,
    rounded: bool = True,
    glyph: float = 0.74,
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
    for points in (LEFT_BRACKET, RIGHT_BRACKET, _wave_points()):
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
