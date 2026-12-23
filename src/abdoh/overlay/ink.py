"""What Abdoh draws on the screen, as pictures (ABDOH_EPIC_20.md, story 266): no window here.

A mark (a circle around a button, an arrow, a box, a pointer that flies to a spot, a label) is
drawn like ink from a pen: its stroke grows along its path, then its label slides in, then it
stays, then it fades. A soft glow under a bright core makes it read on any background, light or
dark. `tile(mark, now)` draws one mark at one moment into a small RGBA picture placed on its
screen, so a 4K screen costs no more than the marks on it; the window (overlay/window.py) only
puts tiles together.

Coordinates are the screen's own pixels, from its top left corner. `scale` follows the screen's
size, so marks look the same on a laptop and on a 4K monitor.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Abdoh's colours: a cyan ink with a violet edge, green when a step is done, amber for "careful".
INK = (45, 226, 230)
VIOLET = (167, 139, 250)
COLORS = {
    "ink": INK, "cyan": INK, "teal": (45, 212, 191), "blue": (96, 165, 250), "violet": VIOLET,
    "purple": VIOLET, "pink": (244, 114, 182), "green": (52, 211, 153), "amber": (251, 191, 36),
    "yellow": (250, 204, 21), "orange": (251, 146, 60), "red": (248, 113, 113),
    "white": (241, 245, 249),
}  # fmt: skip
DONE = COLORS["green"]
SS = 2  # drawn at twice the size, then shrunk: smooth edges
FONT_FILES = ("seguisb.ttf", "segoeui.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")

# How long each part takes, in seconds.
DRAW = {"circle": 0.55, "box": 0.5, "arrow": 0.45, "underline": 0.35, "highlight": 0.35,
        "path": 0.6, "step": 0.3, "text": 0.25, "point": 0.5}  # fmt: skip
LABEL_IN = 0.22
FADE = 0.6
BURST = 0.7  # a finished step: the ring opens, sparks fly, a tick


@dataclass
class Mark:
    """One thing drawn on a screen. `points` are the screen's pixels: a circle's centre (and
    `size`, its radius), a box's corners, an arrow's tail and head, a path's points."""

    kind: str
    points: list[tuple[float, float]]
    label: str = ""
    color: tuple[int, int, int] = INK
    size: float = 0.0
    born: float = 0.0
    life: float = 12.0
    start: tuple[float, float] | None = None  # point: where the flying pointer sets off
    done_at: float | None = None  # you clicked it: the burst, then it's gone
    id: int = 0
    step: str = ""  # a step's number
    scale: float = 1.0

    def ends(self) -> float:
        if self.done_at is not None:
            return self.done_at + BURST
        return self.born + self.life

    def target(self) -> tuple[float, float, float, float]:
        """The box the mark is about (left, top, right, bottom): where a click counts."""
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        if self.kind in ("circle", "point", "step"):
            r = self.size or 28 * self.scale
            return xs[0] - r, ys[0] - r, xs[0] + r, ys[0] + r
        return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Tile:
    """A drawn mark: an RGBA picture and where its top left corner goes on the screen."""

    left: int
    top: int
    image: Image.Image
    extras: list = field(default_factory=list)

    @property
    def box(self) -> tuple[int, int, int, int]:
        return self.left, self.top, self.left + self.image.width, self.top + self.image.height


def scale_for(width: int, height: int) -> float:
    """How big marks are on a screen of this size (1 on a 1080p screen)."""
    return max(1.0, min(2.5, min(width / 1920, height / 1080)))


def ease(t: float) -> float:
    """Ease in and out (0 to 1)."""
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def ease_out(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


@lru_cache(maxsize=16)
def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in FONT_FILES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


# ----- paths: every mark is a line that a pen follows -----


def _circle_path(cx: float, cy: float, r: float, seed: int) -> list[tuple[float, float]]:
    """A circle as a hand draws it: it starts a little up and left, goes round once and a bit
    more, and isn't quite round."""
    start = math.radians(200 + (seed % 7) * 9)
    turns = 1.12
    out = []
    steps = 72
    for i in range(steps + 1):
        a = start + 2 * math.pi * turns * i / steps
        wobble = 1 + 0.035 * math.sin(3 * a + seed) + 0.05 * (i / steps)
        out.append((cx + r * 1.08 * wobble * math.cos(a), cy + r * 0.92 * wobble * math.sin(a)))
    return out


def _box_path(x0: float, y0: float, x1: float, y1: float, radius: float):
    """A rounded box, drawn from its top left corner round once."""
    r = min(radius, abs(x1 - x0) / 2, abs(y1 - y0) / 2)
    out = []

    def arc(cx, cy, a0):
        for i in range(7):
            a = math.radians(a0 + 90 * i / 6)
            out.append((cx + r * math.cos(a), cy + r * math.sin(a)))

    arc(x0 + r, y0 + r, 180)
    arc(x1 - r, y0 + r, 270)
    arc(x1 - r, y1 - r, 0)
    arc(x0 + r, y1 - r, 90)
    out.append(out[0])
    return out


def _curve(p0, p1, bend: float = 0.14, steps: int = 40):
    """A gently bent line from p0 to p1 (a quadratic curve)."""
    (x0, y0), (x1, y1) = p0, p1
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    cx, cy = (
        (x0 + x1) / 2 - dy / length * length * bend,
        (y0 + y1) / 2 + dx / length * length * bend,
    )
    return [((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1,
             (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1)
            for t in (i / steps for i in range(steps + 1))]  # fmt: skip


def _smooth(points, per: int = 8):
    """A path through the points (Catmull-Rom), for free hand drawings."""
    if len(points) < 3:
        return list(points)
    pts = [points[0], *points, points[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t
                                    + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                                    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                             for k in (0, 1)))  # fmt: skip
    out.append(points[-1])
    return out


def _part(path, fraction: float):
    """The first `fraction` of a path, by length (the pen so far)."""
    if fraction >= 1 or len(path) < 2:
        return list(path)
    lengths = [math.dist(a, b) for a, b in zip(path, path[1:], strict=False)]
    want = sum(lengths) * max(0.0, fraction)
    out = [path[0]]
    for (a, b), length in zip(zip(path, path[1:], strict=False), lengths, strict=False):
        if want <= length:
            t = want / length if length else 0
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            return out
        want -= length
        out.append(b)
    return out


def path_of(mark: Mark) -> list[tuple[float, float]]:
    s = mark.scale
    p = mark.points
    if mark.kind == "circle":
        return _circle_path(p[0][0], p[0][1], mark.size or 34 * s, mark.id)
    if mark.kind == "box":
        pad = 6 * s
        return _box_path(p[0][0] - pad, p[0][1] - pad, p[1][0] + pad, p[1][1] + pad, 10 * s)
    if mark.kind == "arrow":
        return _curve(p[0], p[1])
    if mark.kind == "underline":
        (x0, y0), (x1, y1) = p[0], p[-1]
        y = max(y0, y1) + 5 * s
        return [(x0 + (x1 - x0) * i / 30, y + 2.2 * s * math.sin(i / 30 * math.pi * 3))
                for i in range(31)]  # fmt: skip
    if mark.kind == "path":
        return _smooth(p)
    return list(p)


# ----- drawing -----


def _blank(width: float, height: float) -> Image.Image:
    return Image.new("RGBA", (max(1, math.ceil(width)) * SS, max(1, math.ceil(height)) * SS))


def _neon(canvas: Image.Image, lines: list[list[tuple[float, float]]], color, width: float,
          alpha: float, dots: list[tuple[float, float, float]] = ()) -> Image.Image:  # fmt: skip
    """Glowing strokes on `canvas` (drawn at SS times): a soft wide glow, the colour, and a
    light core, like a neon tube. `dots` are filled circles (x, y, r) drawn the same way. The
    glow is blurred at a quarter of the size: the same look, many times quicker."""
    w, h = canvas.size
    shape = Image.new("L", (w, h))
    core = Image.new("L", (w, h))
    body, inner = ImageDraw.Draw(shape), ImageDraw.Draw(core)
    stroke = max(2, round(width * SS))
    thin = max(1, round(stroke * 0.38))
    for line in lines:
        pts = [(x * SS, y * SS) for x, y in line]
        if len(pts) >= 2:
            body.line(pts, fill=255, width=stroke, joint="curve")
            inner.line(pts, fill=255, width=thin, joint="curve")
        for x, y in (pts[0], pts[-1]) if pts else ():
            r = stroke / 2
            body.ellipse((x - r, y - r, x + r, y + r), fill=255)
    for x, y, r in dots:
        body.ellipse(((x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS), fill=255)
        r *= 0.45
        inner.ellipse(((x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS), fill=255)
    small = shape.reduce(4) if w >= 8 and h >= 8 else shape
    glow = small.filter(ImageFilter.GaussianBlur(max(1.0, stroke * 2.2 / 4))).resize((w, h))
    light = tuple(round(c + (255 - c) * 0.65) for c in color)
    out = canvas
    for mask, rgb, strength in ((glow, color, 0.9 * alpha), (shape, color, alpha),
                                (core, light, 0.8 * alpha)):  # fmt: skip
        layer = Image.new("RGBA", (w, h), (*rgb, 0))
        layer.putalpha(mask.point(lambda v, k=strength: round(v * k)))
        out = Image.alpha_composite(out, layer)
    return out


def _bubble(text: str, scale: float, color, alpha: float, big: bool = False) -> Image.Image:
    """A label: white words on dark glass with an ink edge (at SS times)."""
    size = round((19 if big else 15) * scale * SS)
    face = font(size)
    lines = _wrap(text, face, 340 * scale * SS)
    pad_x, pad_y = 12 * scale * SS, 8 * scale * SS
    gap = round(size * 0.25)
    sizes = [face.getbbox(line) for line in lines]
    text_w = max((b[2] - b[0]) for b in sizes) if sizes else 0
    line_h = max(1, max((b[3] - b[1]) for b in sizes) if sizes else size)
    w = round(text_w + 2 * pad_x)
    h = round(len(lines) * line_h + (len(lines) - 1) * gap + 2 * pad_y)
    image = Image.new("RGBA", (w + 8 * SS, h + 8 * SS))
    draw = ImageDraw.Draw(image)
    box = (4 * SS, 4 * SS, 4 * SS + w, 4 * SS + h)
    radius = round(10 * scale * SS)
    draw.rounded_rectangle(box, radius, fill=(13, 17, 26, round(222 * alpha)),
                           outline=(*color, round(170 * alpha)), width=max(2, SS))  # fmt: skip
    y = box[1] + pad_y
    for line, b in zip(lines, sizes, strict=False):
        draw.text((box[0] + pad_x - b[0], y - b[1]), line, font=face,
                  fill=(248, 250, 252, round(255 * alpha)))  # fmt: skip
        y += line_h + gap
    return image


def _wrap(text: str, face, width: float) -> list[str]:
    words = " ".join(str(text).split()).split(" ")
    lines, line = [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if line and face.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines[:4] or [""]


POINTER = [(0, 0), (0, 17), (4.5, 13), (7.5, 20), (10, 19), (7, 12.2), (12.5, 12.2)]


def _pointer(draw: ImageDraw.ImageDraw, x: float, y: float, scale: float, color, alpha: float):
    k = 1.55 * scale * SS
    shape = [(x * SS + px * k, y * SS + py * k) for px, py in POINTER]
    edge = (255, 255, 255, round(240 * alpha))
    width = max(2, round(SS * scale))
    draw.polygon(shape, fill=(*color, round(255 * alpha)), outline=edge, width=width)


def life_alpha(mark: Mark, now: float) -> float:
    """How visible the mark is: fading out at the end (or after its burst)."""
    if mark.done_at is not None:
        return max(0.0, 1 - (now - mark.done_at) / BURST)
    left = mark.born + mark.life - now
    return max(0.0, min(1.0, left / FADE))


def tile(mark: Mark, now: float, screen: tuple[int, int] | None = None) -> Tile | None:
    """The mark at `now` (seconds, the same clock as `born`), or None when it's gone. `screen`
    (width, height) keeps labels on the screen."""
    age = now - mark.born
    if age < 0 or now >= mark.ends():
        return None
    alpha = life_alpha(mark, now)
    s = mark.scale
    width = 4.2 * s
    margin = 26 * s
    color = mark.color
    lines: list[list[tuple[float, float]]] = []
    dots: list[tuple[float, float, float]] = []
    fill = None
    pointer = None
    progress = ease(age / DRAW.get(mark.kind, 0.4))
    path = path_of(mark)

    if mark.kind == "point":
        (tx, ty) = mark.points[0]
        sx, sy = mark.start or (tx - 160 * s, ty + 120 * s)
        fly = ease(age / 0.45)
        trail = _curve((sx, sy), (tx, ty), bend=0.22)
        if fly < 1:
            here = _part(trail, fly)
            lines.append(here[max(0, len(here) - 14) :])
            pointer = here[-1]
        else:
            pointer = (tx, ty)
            ring = (age - 0.45) % 1.6 / 1.6  # a ripple every 1.6 s
            r0 = 16 * s
            lines.append(_circle_path(tx, ty, r0 * (1 + 1.6 * ease_out(ring)), 0)[:73])
            dots.append((tx, ty, 5 * s))
        reach = 16 * s * 2.8  # the ripple at its widest
        path = [(tx - reach, ty - reach), (tx + reach, ty + reach)]
        if fly < 1:
            path.append((sx, sy))
    elif mark.kind == "tap":  # Abdoh clicked here (ABDOH_EPIC_21.md): one ring opens, fades
        (tx, ty) = mark.points[0]
        t = min(1.0, age / max(0.05, mark.life))
        lines.append(_circle_path(tx, ty, 10 * s * (1 + 2.2 * ease_out(t)), 0)[:73])
        dots.append((tx, ty, 4.5 * s * (1 - t) + 0.5))
        reach = 10 * s * 3.4
        path = [(tx - reach, ty - reach), (tx + reach, ty + reach)]
    elif mark.kind == "step":
        pop = ease_out(age / DRAW["step"])
        r = (mark.size or 15 * s) * (0.6 + 0.5 * pop - 0.1 * max(0, pop - 0.8) * 5)
        dots.append((mark.points[0][0], mark.points[0][1], r))
    elif mark.kind == "highlight":
        (x0, y0), (x1, y1) = mark.points[0], mark.points[-1]
        fill = (x0 - 4 * s, y0 - 3 * s, x0 + (x1 - x0 + 8 * s) * progress - 4 * s, y1 + 3 * s)
        path = [(x0 - 4 * s, y0 - 3 * s), (x1 + 4 * s, y1 + 3 * s)]
    elif mark.kind != "text":
        lines.append(_part(path, progress))
        if mark.kind == "arrow" and progress >= 1:
            lines.extend(_arrow_head(path, 16 * s))

    if mark.done_at is not None:  # done: a green ring opens, sparks fly out, a tick
        burst = ease_out((now - mark.done_at) / BURST)
        x0, y0, x1, y1 = mark.target()
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        r = max(x1 - x0, y1 - y0) / 2 + 10 * s
        color = DONE
        lines = [_circle_path(cx, cy, r * (1 + 0.5 * burst), 1)[:73]]
        for i in range(10):
            a = 2 * math.pi * i / 10
            d0, d1 = r * (1 + 0.6 * burst), r * (1.2 + 1.1 * burst)
            lines.append([(cx + d0 * math.cos(a), cy + d0 * math.sin(a)),
                          (cx + d1 * math.cos(a), cy + d1 * math.sin(a))])  # fmt: skip
        tick = _part([(cx - 9 * s, cy), (cx - 2 * s, cy + 7 * s), (cx + 11 * s, cy - 8 * s)],
                     min(1.0, burst * 2.5))  # fmt: skip
        lines.append(tick)
        pointer = None
        dots = []
        fill = None
        path = [(cx - r * 2.4, cy - r * 2.4), (cx + r * 2.4, cy + r * 2.4)]

    xs = [p[0] for p in path] + [d[0] - d[2] for d in dots] + [d[0] + d[2] for d in dots]
    ys = [p[1] for p in path] + [d[1] - d[2] for d in dots] + [d[1] + d[2] for d in dots]
    if pointer is not None:
        xs += [pointer[0], pointer[0] + 24 * s]
        ys += [pointer[1], pointer[1] + 34 * s]
    left, top = math.floor(min(xs) - margin), math.floor(min(ys) - margin)
    right, bottom = math.ceil(max(xs) + margin), math.ceil(max(ys) + margin)
    canvas = _blank(right - left, bottom - top)

    def local(points):
        return [(x - left, y - top) for x, y in points]

    if fill is not None:
        draw = ImageDraw.Draw(canvas)
        fx0, fy0, fx1, fy1 = fill
        if fx1 > fx0:
            box = ((fx0 - left) * SS, (fy0 - top) * SS, (fx1 - left) * SS, (fy1 - top) * SS)
            draw.rounded_rectangle(box, round(6 * s * SS), fill=(*color, round(80 * alpha)))
            canvas = _neon(canvas, [local([(fx0, fy1), (fx1, fy1)])], color, 2.2 * s, alpha)
    if lines or dots:
        canvas = _neon(canvas, [local(line) for line in lines if line], color, width, alpha,
                       [(x - left, y - top, r) for x, y, r in dots])  # fmt: skip
    if mark.kind == "step" and mark.done_at is None:
        face = font(round(17 * s * SS))
        x, y = mark.points[0]
        dark = (8, 12, 20, round(255 * alpha))
        where = ((x - left) * SS, (y - top) * SS)
        ImageDraw.Draw(canvas).text(where, mark.step or "1", font=face, anchor="mm", fill=dark)
    if pointer is not None:
        _pointer(ImageDraw.Draw(canvas), pointer[0] - left, pointer[1] - top, s, color, alpha)
    image = canvas.reduce(SS)
    out = Tile(left, top, image)

    label_at = DRAW.get(mark.kind, 0.4) * (0.7 if mark.kind != "text" else 0)
    if mark.label and mark.done_at is None and age >= label_at:
        shown = ease_out((age - label_at) / LABEL_IN) * alpha
        bubble = _bubble(mark.label, s, mark.color, shown, big=mark.kind == "text")
        bubble = bubble.reduce(SS)
        bx, by = _label_place(mark, bubble.size, screen)
        by += round((1 - ease_out((age - label_at) / LABEL_IN)) * 8 * s)
        out.extras.append(Tile(bx, by, bubble))
    return out


def _arrow_head(path, size: float):
    (x0, y0), (x1, y1) = path[-4], path[-1]
    a = math.atan2(y1 - y0, x1 - x0)
    left = (x1 - size * math.cos(a - 0.5), y1 - size * math.sin(a - 0.5))
    right = (x1 - size * math.cos(a + 0.5), y1 - size * math.sin(a + 0.5))
    return [[left, (x1, y1)], [right, (x1, y1)]]


def _label_place(mark: Mark, size: tuple[int, int], screen) -> tuple[int, int]:
    """Where a label goes: beside the mark (below and right of a point, above a box, at the
    tail of an arrow), kept on the screen."""
    s = mark.scale
    w, h = size
    x0, y0, x1, y1 = mark.target()
    if mark.kind == "point":
        x, y = mark.points[0][0] + 26 * s, mark.points[0][1] + 30 * s
        if screen is not None and y + h > screen[1] - 4:  # near the bottom: above it instead
            y = mark.points[0][1] - h - 34 * s
    elif mark.kind == "arrow":
        (tx, ty) = mark.points[0]
        x, y = tx - w / 2, ty + (14 * s if ty >= mark.points[1][1] else -h - 14 * s)
    elif mark.kind == "text":
        x, y = mark.points[0][0], mark.points[0][1]
    else:
        x, y = x0, y0 - h - 12 * s
        if y < 0:
            y = y1 + 14 * s
    if screen is not None:
        x = min(max(4, x), screen[0] - w - 4)
        y = min(max(4, y), screen[1] - h - 4)
    return round(x), round(y)


def tiles(mark: Mark, now: float, screen=None) -> list[Tile]:
    """The mark and its label, as tiles (none when it's gone)."""
    out = tile(mark, now, screen)
    if out is None:
        return []
    return [Tile(out.left, out.top, out.image), *out.extras]


# ----- the screen's edge while Abdoh watches, and a sweep when it looks once -----

EDGE = 34  # the glow's depth at scale 1


def edge_strips(width: int, height: int, now: float, alpha: float = 1.0,
                scale: float = 1.0) -> list[Tile]:  # fmt: skip
    """A soft light around the screen's edge, its colours slowly going round: Abdoh is watching
    this screen. Four tiles (top, bottom, left, right)."""
    depth = max(8, round(EDGE * scale))
    breathe = 0.72 + 0.28 * math.sin(now * 2 * math.pi / 3.2)
    falloff = np.exp(-np.arange(depth, dtype=np.float32) / (depth / 4.2)) * breathe * alpha
    falloff = (falloff * 255).clip(0, 255).astype(np.uint8)
    perimeter = 2 * (width + height)
    out = []

    def strip(positions, horizontal: bool, flip: bool):
        u = (positions / perimeter - now / 9.0) % 1.0
        mix = (0.5 + 0.5 * np.cos(u * 2 * np.pi * 2))[:, None]
        rgb = np.array(INK, np.float32) * mix + np.array(VIOLET, np.float32) * (1 - mix)
        line = np.empty((len(positions), 4), np.uint8)  # one line along the edge, then copied
        line[:, :3] = rgb.clip(0, 255)
        a = falloff[::-1] if flip else falloff
        if horizontal:  # rows: depth, columns: along the edge
            px = np.repeat(line[None], depth, axis=0)
            px[..., 3] = a[:, None]
        else:
            px = np.repeat(line[:, None], depth, axis=1)
            px[..., 3] = a[None, :]
        return Image.fromarray(px, "RGBA")

    xs = np.arange(width, dtype=np.float32)
    ys = np.arange(height, dtype=np.float32)
    out.append(Tile(0, 0, strip(xs, True, False)))
    out.append(Tile(0, height - depth, strip(width + height + (width - xs), True, True)))
    out.append(Tile(0, 0, strip(2 * width + height + (height - ys), False, False)))
    out.append(Tile(width - depth, 0, strip(width + ys, False, True)))
    return out


SWEEP = 0.55


def sweep(width: int, height: int, age: float, scale: float = 1.0) -> list[Tile]:
    """A band of light passing down the screen once: Abdoh just took a look."""
    if age < 0 or age >= SWEEP:
        return []
    band = round(120 * scale)
    y = round(-band + (height + band) * ease(age / SWEEP))
    fade = np.linspace(0, 1, band, dtype=np.float32) ** 2.2
    px = np.empty((band, width, 4), np.float32)
    px[..., :3] = np.array(INK, np.float32)
    px[..., 3] = (fade * 70)[:, None]
    px[-max(2, round(2 * scale)) :, :, :3] = 235
    px[-max(2, round(2 * scale)) :, :, 3] = 200
    top = max(0, y)
    image = Image.fromarray(px.clip(0, 255).astype(np.uint8), "RGBA").crop(
        (0, top - y, width, band)
    )
    return [Tile(0, top, image)] if image.height > 0 and top < height else []


def compose(size: tuple[int, int], parts: list[Tile], under: Image.Image | None = None):
    """The tiles on one picture of the screen (for tests and the PR's pictures): on `under`
    (a screenshot) or on transparent."""
    base = (under.convert("RGBA") if under is not None else Image.new("RGBA", size)).copy()
    for part in parts:
        layer = Image.new("RGBA", base.size)
        layer.paste(part.image, (part.left, part.top))
        base = Image.alpha_composite(base, layer)
    return base
