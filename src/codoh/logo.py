"""Codoh's logo: curly braces with a sound wave between them ("code that listens"), white on
an indigo-to-blue tile.

One drawing behind every bitmap icon: tray icon, executable & Start Menu shortcut icon, and
phone PWA home-screen icons. Coordinates live in a 24-unit box matching `SVG`.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

INDIGO = ((79, 70, 229), (37, 99, 235))  # #4f46e5 top-left to #2563eb bottom-right

STATUS_COLORS: dict[str, tuple[int, int, int]] = {
    "idle": (79, 70, 229),  # #4f46e5 indigo
    "working": (37, 99, 235),  # #2563eb blue
    "waiting": (217, 119, 6),  # #d97706 amber (waiting for approval / answer)
    "error": (220, 38, 38),  # #dc2626 red
}

BRACE_TIP_X, BRACE_STEM_X, BRACE_TOP_Y, BRACE_HOOK_R = 1.8, 4.1, 3.6, 2.2
WAVE_X, WAVE_Y, HUMP, RISE = 7.4, 12.0, 4.6, 4.2  # "~" wave centered at x=12, y=12
STROKE_WIDTH = 2.6
WAVE_WIDTH = 2.7

SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-linecap="round" '
    'stroke-linejoin="round" stroke-width="2.6">'
    '<path d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12'
    'a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"/>'
    '<path d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 '
    '2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"/>'
    '<path class="wave" d="M7.4 12q2.3-4.2 4.6 0t4.6 0"/>'
    "</svg>"
)

SCALE = 4  # render 4x and downsample with LANCZOS for smooth anti-aliased edges


def _arc(
    cx: float, cy: float, r: float, a0: float, a1: float, steps: int = 20
) -> list[tuple[float, float]]:
    return [
        (
            cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
            cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / steps)),
        )
        for i in range(steps + 1)
    ]


def brace_points(steps: int = 20) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Sample the left and right curly braces in the 24-unit coordinate box."""
    beak_r = BRACE_STEM_X - BRACE_TIP_X
    top_hook = _arc(
        BRACE_STEM_X + BRACE_HOOK_R, BRACE_TOP_Y + BRACE_HOOK_R, BRACE_HOOK_R, -90, -180, steps
    )
    mid_in = _arc(BRACE_TIP_X, 12.0 - beak_r, beak_r, 0, 90, steps)
    mid_out = _arc(BRACE_TIP_X, 12.0 + beak_r, beak_r, -90, 0, steps)
    bot_hook = _arc(
        BRACE_STEM_X + BRACE_HOOK_R, 24.0 - BRACE_TOP_Y - BRACE_HOOK_R, BRACE_HOOK_R, 180, 90, steps
    )
    left = top_hook + mid_in + mid_out[1:] + bot_hook
    right = [(24.0 - x, y) for x, y in left]
    return left, right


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
    glyph: float = 0.80,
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
    left_brace, right_brace = brace_points()
    for points, width in (
        (left_brace, STROKE_WIDTH),
        (right_brace, STROKE_WIDTH),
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
