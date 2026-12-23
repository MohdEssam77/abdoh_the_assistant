"""Codoh's logo: sculpted curly braces with a sound wave between them ("code that listens").

Floats without a background tile on Windows (taskbar, .exe, Start Menu, tray) and inside the
desktop, phone, and docs UI. Phone PWA home-screen icons (:func:`phone_tile`) place the same
sculpted mark on an obsidian dark tile so iOS and Android mask corners cleanly.
Coordinates live in a 24-unit box matching `SVG`.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw

INDIGO = ((79, 70, 229), (37, 99, 235))  # #4f46e5 top-left to #2563eb bottom-right
OBSIDIAN = ((13, 16, 24), (23, 29, 46))  # #0d1018 top-left to #171d2e bottom-right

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

BRACE_STOPS = (
    (0.0, (0.48, 0.40, 0.98)),  # #7a66fa
    (0.52, (0.31, 0.27, 0.90)),  # #4f46e5
    (1.0, (0.14, 0.42, 0.94)),  # #246bf0
)
WAVE_STOPS = (
    (0.0, (0.36, 0.62, 1.0)),  # #5c9eff
    (0.5, (0.18, 0.78, 0.96)),  # #2ec7f5
    (1.0, (0.10, 0.74, 0.78)),  # #1abdc7
)

SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke-linecap="round" '
    'stroke-linejoin="round" stroke-width="2.6">'
    "<defs>"
    '<linearGradient id="cb" x1="2" y1="3" x2="22" y2="21" gradientUnits="userSpaceOnUse">'
    '<stop offset="0%" stop-color="#7a66fa"/>'
    '<stop offset="52%" stop-color="#4f46e5"/>'
    '<stop offset="100%" stop-color="#246bf0"/>'
    "</linearGradient>"
    '<linearGradient id="cw" x1="7" y1="12" x2="17" y2="12" gradientUnits="userSpaceOnUse">'
    '<stop offset="0%" stop-color="#5c9eff"/>'
    '<stop offset="50%" stop-color="#2ec7f5"/>'
    '<stop offset="100%" stop-color="#1abdc7"/>'
    "</linearGradient>"
    "</defs>"
    '<path stroke="url(#cb)" d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12'
    'a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"/>'
    '<path stroke="url(#cb)" d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 '
    '2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"/>'
    '<path class="wave" stroke="url(#cw)" stroke-width="2.7" d="M7.4 12q2.3-4.2 4.6 0t4.6 0"/>'
    "</svg>"
)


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


def wave_points(steps: int = 24) -> list[tuple[float, float]]:
    """Sample the two quadratic humps of the sound wave in the 24-unit coordinate box."""
    points: list[tuple[float, float]] = []
    for i in range(2):
        x0, bend = WAVE_X + i * HUMP, -RISE if i == 0 else RISE
        for s in range(steps + i):
            t = s / steps
            points.append((x0 + HUMP * t, WAVE_Y + 2 * t * (1 - t) * bend))
    return points


def _polyline_sdf(x: np.ndarray, y: np.ndarray, pts: list[tuple[float, float]]) -> np.ndarray:
    d2 = np.full(x.shape, 1e9, dtype=np.float32)
    for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:], strict=False):
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 < 1e-12:
            continue
        t = ((x - x1) * dx + (y - y1) * dy) / l2
        np.clip(t, 0.0, 1.0, out=t)
        px = x1 + t * dx
        py = y1 + t * dy
        np.minimum(d2, (x - px) ** 2 + (y - py) ** 2, out=d2)
    return np.sqrt(d2)


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _lerp_color(t: np.ndarray, stops: tuple[tuple[float, tuple[float, float, float]], ...]):
    t = np.clip(t, 0.0, 1.0)
    out = np.zeros(t.shape + (3,), dtype=np.float32)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        mask = (t >= p0) & (t <= p1 if i == len(stops) - 2 else t < p1)
        if not np.any(mask):
            continue
        f = (t[mask] - p0) / max(p1 - p0, 1e-6)
        for ch in range(3):
            out[..., ch][mask] = c0[ch] + (c1[ch] - c0[ch]) * f
    return out


def _shade_tube(
    d: np.ndarray,
    radius: float,
    base_rgb: np.ndarray,
    *,
    spec_pow: float,
    spec_str: float,
    rim_str: float,
    rim_col: tuple[float, float, float],
    ambient: float,
) -> np.ndarray:
    gy, gx = np.gradient(d)
    mag = np.sqrt(gx * gx + gy * gy) + 1e-6
    u = np.clip(d / radius, 0.0, 0.995)
    nz = np.sqrt(np.maximum(1.0 - u * u, 0.0))
    nx, ny = (gx / mag) * u, (gy / mag) * u

    lx, ly, lz = -0.35, -0.70, 0.62
    ll = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / ll, ly / ll, lz / ll
    diff = np.clip(nx * lx + ny * ly + nz * lz, 0.0, 1.0)

    hx, hy, hz = lx, ly, lz + 1.0
    hl = math.sqrt(hx * hx + hy * hy + hz * hz)
    spec = np.clip(nx * (hx / hl) + ny * (hy / hl) + nz * (hz / hl), 0.0, 1.0) ** spec_pow
    fresnel = (1.0 - nz) ** 2.4

    shade = (ambient + (1.0 - ambient) * (0.35 + 0.65 * diff))[..., None]
    lit = base_rgb * shade
    lit = lit + spec[..., None] * spec_str
    lit = lit + fresnel[..., None] * rim_str * np.array(rim_col, dtype=np.float32)
    return np.clip(lit, 0.0, 1.0)


def _composite(base: np.ndarray, top: np.ndarray) -> np.ndarray:
    sa, da = top[..., 3:4], base[..., 3:4]
    out_a = sa + da * (1.0 - sa)
    out_rgb = (top[..., :3] * sa + base[..., :3] * da * (1.0 - sa)) / np.maximum(out_a, 1e-6)
    return np.concatenate([np.clip(out_rgb, 0.0, 1.0), np.clip(out_a, 0.0, 1.0)], axis=-1)


def _gradient(size: int, palette: tuple[tuple[int, int, int], tuple[int, int, int]]) -> Image.Image:
    down = Image.linear_gradient("L").resize((size, size))
    diagonal = ImageChops.add(down, down.transpose(Image.Transpose.TRANSPOSE), scale=2)
    start, end = (Image.new("RGB", (size, size), c) for c in palette)
    return Image.composite(end, start, diagonal)


def _render_mark(
    size: int,
    *,
    color: tuple[int, int, int] | None = None,
    glyph: float = 0.90,
    glow: float = 0.0,
) -> Image.Image:
    # Supersample small icons (<= 96px) at 2x for crisp anti-aliased edges.
    render_sz = size * 2 if size <= 96 else size
    coords = np.linspace(0, render_sz - 1, render_sz, dtype=np.float32)
    unit = render_sz * glyph / 24.0
    offset = (render_sz - 24.0 * unit) / 2.0
    gx = (coords - offset) / unit
    x, y = np.meshgrid(gx, gx)

    left, right = brace_points()
    d_b = np.minimum(_polyline_sdf(x, y, left), _polyline_sdf(x, y, right))
    d_w = _polyline_sdf(x, y, wave_points())

    aa = 1.15 / unit
    r_b, r_w = STROKE_WIDTH / 2.0, WAVE_WIDTH / 2.0
    a_b = 1.0 - _smoothstep(r_b - aa, r_b + aa, d_b)
    a_w = 1.0 - _smoothstep(r_w - aa, r_w + aa, d_w)

    tx = np.clip((x - 1.5) / 21.0, 0.0, 1.0)
    ty = np.clip((y - 3.0) / 18.0, 0.0, 1.0)
    td = np.clip(0.55 * tx + 0.45 * ty, 0.0, 1.0)
    tw = np.clip((x - 7.0) / 10.0, 0.0, 1.0)

    if color is None:
        b_col = _lerp_color(td, BRACE_STOPS)
        w_col = _lerp_color(tw, WAVE_STOPS)
        b_rim, w_rim = (0.75, 0.85, 1.0), (0.85, 0.96, 1.0)
    else:
        base = np.array([c / 255.0 for c in color], dtype=np.float32)
        hi = np.clip(base * 1.24 + 0.08, 0.0, 1.0)
        lo = np.clip(base * 0.86, 0.0, 1.0)
        b_col = _lerp_color(td, ((0.0, tuple(hi)), (0.55, tuple(base)), (1.0, tuple(lo))))
        w_col = _lerp_color(tw, ((0.0, tuple(hi)), (1.0, tuple(base))))
        b_rim = w_rim = tuple(hi)

    b_rgb = _shade_tube(
        d_b, r_b, b_col, spec_pow=22, spec_str=0.22, rim_str=0.10, rim_col=b_rim, ambient=0.76
    )
    w_rgb = _shade_tube(
        d_w, r_w, w_col, spec_pow=24, spec_str=0.28, rim_str=0.14, rim_col=w_rim, ambient=0.78
    )

    out = np.zeros((render_sz, render_sz, 4), dtype=np.float32)
    if glow > 0.0:
        g_b = np.exp(-np.maximum(d_b - r_b, 0.0) * 0.65) * (0.20 * glow)
        g_w = np.exp(-np.maximum(d_w - r_w, 0.0) * 0.55) * (0.34 * glow)
        a_g = np.clip(g_b + g_w, 0.0, 0.55)
        rgb_g = (
            np.array([0.34, 0.32, 0.94], dtype=np.float32) * g_b[..., None]
            + np.array([0.16, 0.78, 0.95], dtype=np.float32) * g_w[..., None]
        )
        out[..., :3] = rgb_g / np.maximum(a_g[..., None], 1e-4)
        out[..., 3] = a_g

    out = _composite(out, np.concatenate([b_rgb, a_b[..., None]], axis=-1))
    out = _composite(out, np.concatenate([w_rgb, a_w[..., None]], axis=-1))
    img = Image.fromarray(np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGBA")
    return img if render_sz == size else img.resize((size, size), Image.LANCZOS)


def tile(
    size: int,
    color: tuple[int, int, int] | None = None,
    rounded: bool = True,
    glyph: float = 0.90,
    background: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
) -> Image.Image:
    """Render Codoh's logo as a ``size x size`` RGBA image.

    Floats transparently when ``background`` is None (default for desktop `.ico` and tray icons).
    Pass ``background=OBSIDIAN`` (or call :func:`phone_tile`) for a solid-backed app tile.
    """
    if background is None:
        return _render_mark(size, color=color, glyph=glyph)

    ground = _gradient(size, background).convert("RGBA")
    if rounded:
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, size - 1, size - 1), radius=size / 4, fill=255
        )
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(ground, (0, 0), mask)
    else:
        canvas = ground
    mark = _render_mark(size, color=color, glyph=glyph, glow=1.0)
    return Image.alpha_composite(canvas, mark)


def phone_tile(size: int, rounded: bool = False, glyph: float = 0.76) -> Image.Image:
    """Obsidian dark tile with the sculpted Codoh mark for iOS/Android home-screen icons."""
    return tile(size, rounded=rounded, glyph=glyph, background=OBSIDIAN)


def status_tile(status: str = "idle", size: int = 64, rounded: bool = True) -> Image.Image:
    """Convenience helper for tray icons keyed by status name (idle/working/waiting/error)."""
    color = None if status == "idle" else STATUS_COLORS.get(status, STATUS_COLORS["idle"])
    return tile(size, color=color, rounded=rounded)


def save_icon(path: Path) -> Path:
    """Write a multi-resolution Windows .ico file for Codoh at ``path``."""
    from abdoh_core.shortcut import make_icon

    return make_icon(tile, path)
