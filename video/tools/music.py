"""The launch video's soundtrack: 55 s on a 120 BPM grid, dark room -> lofi jazz -> outro.

Effects sit on the same grid and in the same key; the music ducks under every voice line in
src/timeline.json.   ..\\.venv\\Scripts\\python tools\\music.py  -> public/audio/music.wav
"""

import json
import wave
from pathlib import Path

import numpy as np

VIDEO = Path(__file__).resolve().parents[1]
TL = json.loads((VIDEO / "src" / "timeline.json").read_text(encoding="utf-8"))
SR = 44100
LEN = float(TL["seconds"])
N = int(SR * LEN)
BEAT = 60 / TL["bpm"]
GROOVE = 12.0  # "Work mode": the monitors come on and the band comes in
OUTRO = TL["scenes"]["outro"][0]
rng = np.random.default_rng(11)
L = np.zeros(N)
R = np.zeros(N)
FX_L = np.zeros(N)  # effects: not ducked under voices
FX_R = np.zeros(N)


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def smooth(x, n):
    return np.convolve(x, np.ones(n) / n, mode="same") if n > 1 else x


def add(sig, t, gain=1.0, pan=0.0, fx=False):
    i = int(round(t * SR))
    if i >= N or i + len(sig) <= 0:
        return
    if i < 0:
        sig, i = sig[-i:], 0
    sig = sig[: N - i] * gain
    lo, ro = (FX_L, FX_R) if fx else (L, R)
    lo[i : i + len(sig)] += sig * np.sqrt(0.5 * (1 - pan))
    ro[i : i + len(sig)] += sig * np.sqrt(0.5 * (1 + pan))


def ts(dur):
    return np.arange(int(dur * SR)) / SR


def rhodes(m, dur=1.8, vel=1.0):
    """An electric piano: FM with a fading index, a bell-ish tine on the attack, slow tremolo."""
    t = ts(dur)
    f = hz(m)
    index = 1.4 * vel * np.exp(-t / 0.35) + 0.25
    s = np.sin(2 * np.pi * f * t + index * np.sin(2 * np.pi * f * t))
    s += 0.18 * vel * np.sin(2 * np.pi * f * 14 * t) * np.exp(-t / 0.03)  # tine
    env = np.minimum(1, t / 0.004) * np.exp(-t / 1.1) * np.minimum(1, (dur - t) / 0.08)
    return s * env * (1 + 0.12 * np.sin(2 * np.pi * 4.5 * t))


def bass(m, dur=0.45):
    t = ts(dur)
    f = hz(m)
    s = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t / 0.08)
    s += 0.25 * smooth(rng.standard_normal(len(t)), 40) * np.exp(-t / 0.01)  # the pluck
    return (
        np.tanh(1.4 * s)
        * np.minimum(1, t / 0.006)
        * np.exp(-t / 0.35)
        * np.minimum(1, (dur - t) / 0.04)
    )


def pad(m, dur, bright=0.5):
    t = ts(dur)
    f = hz(m)
    s = sum(np.sin(2 * np.pi * f * h * t + h * 0.7) / h ** (2.2 - bright) for h in range(1, 6))
    s += 0.6 * np.sin(2 * np.pi * f * 1.003 * t)
    env = np.minimum(1, t / 0.8) * np.minimum(1, (dur - t) / 0.9)
    return smooth(s, 10) * env


def kick():
    t = ts(0.4)
    f = 48 + 60 * np.exp(-t / 0.035)
    return np.tanh(1.3 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.2))


def snare():  # a soft, brushed lofi snare
    t = ts(0.3)
    no = rng.standard_normal(len(t))
    body = 0.5 * np.sin(2 * np.pi * 185 * t) * np.exp(-t / 0.05)
    return (smooth(no, 3) - smooth(no, 20)) * np.exp(-t / 0.11) * 0.9 + body


def hat(open_=False):
    t = ts(0.18 if open_ else 0.06)
    no = rng.standard_normal(len(t))
    return (no - smooth(no, 3)) * np.exp(-t / (0.06 if open_ else 0.018))


def whoosh(dur, peak=0.7):
    t = ts(dur)
    no = smooth(rng.standard_normal(len(t)), 7)
    k = t / dur
    return no * np.where(k < peak, (k / peak) ** 2, ((1 - k) / (1 - peak)) ** 1.5)


def thud(depth=1.0):  # a footstep or a chair: low body and a little scuff
    t = ts(0.25)
    body = np.sin(2 * np.pi * (70 + 40 * np.exp(-t / 0.02)) * t) * np.exp(-t / 0.06)
    scuff = smooth(rng.standard_normal(len(t)), 25) * np.exp(-t / 0.04)
    return body * depth + 0.5 * scuff


def click(f=2400):
    t = ts(0.03)
    return np.sin(2 * np.pi * f * t) * np.exp(-t / 0.004) + 0.4 * rng.standard_normal(
        len(t)
    ) * np.exp(-t / 0.002)


def chime(notes, gap=0.11):
    out = np.zeros(int(SR * (gap * len(notes) + 0.9)))
    for i, m in enumerate(notes):
        t = ts(0.8)
        s = np.sin(2 * np.pi * hz(m) * t) + 0.3 * np.sin(2 * np.pi * hz(m) * 2 * t) * np.exp(
            -t / 0.1
        )
        s *= np.minimum(1, t / 0.003) * np.exp(-t / 0.28)
        j = int(i * gap * SR)
        out[j : j + len(s)] += s
    return out


# ---------- 1. the dark room (0 to 12) ----------
room = smooth(rng.standard_normal(int(GROOVE * SR) + SR), 60)  # room tone, very low
room *= np.minimum(1, np.arange(len(room)) / SR / 1.5)
add(room, 0.0, 0.05)
for m in (47, 54, 61):  # Bm(add9), dark and low
    add(pad(m, 7.0, 0.2), 0.0, 0.05, pan={47: 0, 54: -0.3, 61: 0.3}[m])
add(click(1800), 0.5, 0.25, 0.1, fx=True)  # the door's latch
add(thud(0.6), 0.52, 0.18, fx=True)
add(whoosh(1.5, 0.4), 0.55, 0.035, 0.2, fx=True)  # the door swinging
for i, t in enumerate((2.0, 2.5, 3.0, 3.5, 8.5, 9.0, 9.5, 10.0)):  # footsteps
    add(thud(0.8), t, 0.16 if t < 8 else 0.13, -0.15 if i % 2 else 0.15, fx=True)
add(chime([74, 81]), 4.95, 0.10, fx=True)  # Abdoh heard its name
add(click(3200), 6.5, 0.3, -0.3, fx=True)  # the lamps' switch
for m in (43, 50, 54, 57, 59):  # Gmaj9: the room warms up with the light
    add(pad(m, 5.9, 0.55), 6.5, 0.045, pan=(m - 52) / 20)
for t, m in ((7.0, 71), (8.0, 74), (9.0, 78), (10.0, 76)):  # a few slow piano notes
    add(rhodes(m, 2.0, 0.6), t, 0.05, 0.2)
add(thud(1.2), 10.6, 0.14, fx=True)  # sitting down
add(chime([76, 83]), 11.85, 0.08, fx=True)
add(whoosh(1.0, 0.95), 11.0, 0.03)  # a breath in before the band

# ---------- 2. the groove: lofi jazz from "Work mode" to the outro ----------
CHORDS = [  # (rhodes voicing, bass root): Gmaj7, F#m7, Em7, A13
    ([55, 59, 62, 66], 43), ([54, 57, 61, 64], 42), ([52, 55, 59, 62], 40), ([57, 61, 66, 67], 45),
]  # fmt: skip
bar = 0
t = GROOVE
while t < OUTRO - 1e-6:
    voicing, root = CHORDS[bar % 4]
    for hit, vel in ((0.0, 1.0), (1.25, 0.7)):  # comp: the downbeat and the "and" of 3
        if t + hit < OUTRO:
            for j, m in enumerate(voicing):
                add(
                    rhodes(m, 1.6 if hit == 0 else 0.9, vel),
                    t + hit + j * 0.008,
                    0.06,
                    pan=-0.25 + 0.17 * j,
                )
    for off, step in ((0.0, 0), (0.75, 7), (1.0, 12), (1.5, 10)):  # a walking line
        if t + off < OUTRO:
            add(bass(root - 12 + step if step != 12 else root, 0.45), t + off, 0.22)
    for b8 in range(8):  # swung eighths
        at = t + b8 * BEAT / 2 + (BEAT / 6 if b8 % 2 else 0)
        if at < OUTRO:
            add(hat(open_=(b8 == 7 and bar % 2 == 1)), at, 0.035 if b8 % 2 else 0.05, pan=0.3)
    if t < OUTRO:
        add(kick(), t, 0.42)
    if t + 1.25 < OUTRO:
        add(kick(), t + 1.25, 0.3)
    if t + 1.0 < OUTRO:
        add(snare(), t + 1.0, 0.13, -0.05)
    bar += 1
    t += 4 * BEAT
crackle = np.zeros(int((OUTRO - GROOVE + 4) * SR))
pops = rng.integers(0, len(crackle), 900)
crackle[pops] = rng.standard_normal(900)
add(smooth(crackle, 3), GROOVE, 0.12)

for i, at in enumerate(TL["intro"]["monitorsOn"]):  # each monitor powers on: a soft rising blip
    tt = ts(0.35)
    f = hz((74, 78, 81)[i]) * (1 + 0.06 * np.minimum(1, tt / 0.05))
    add(
        np.sin(2 * np.pi * np.cumsum(f) / SR) * np.minimum(1, tt / 0.01) * np.exp(-tt / 0.12),
        at,
        0.06,
        (-0.5, 0, 0.5)[i],
        fx=True,
    )

# ---------- effects in the tour ----------
add(whoosh(1.6, 0.9), 14.9, 0.06, fx=True)  # flying into the screen
scenes = TL["scenes"]
for name in ("watch", "board", "codoh", "memory", "lamps", "phone", "outro"):
    add(whoosh(0.35, 0.8), scenes[name][0] - 0.3, 0.025, fx=True)
for at, m in ((17.2, 78), (19.3, 81), (23.5, 76), (35.5, 81)):  # messages arrive (35.5: tests pass)
    add(chime([m + 12], 0.0), at, 0.045, 0.25, fx=True)
for at in (46.6, 47.4, 48.3, 50.3, 51.7):  # taps on the phone
    add(click(1500), at, 0.15, 0.3, fx=True)
add(chime([69, 73, 76], 0.09), 43.0, 0.06, fx=True)  # the call connects
add(chime([81, 88], 0.08), 52.85, 0.05, 0.2, fx=True)  # the tests pass, on the phone

# ---------- 3. outro: the band resolves to Dmaj9 and rings out ----------
for j, m in enumerate([50, 54, 57, 61, 64]):
    add(rhodes(m, 4.5, 0.9), OUTRO + j * 0.06, 0.07, pan=-0.3 + 0.15 * j)
add(bass(38, 3.0), OUTRO, 0.25)
add(kick(), OUTRO, 0.35)
for i, m in enumerate([69, 73, 76, 81]):  # a last little arpeggio
    add(rhodes(m, 1.8, 0.6), OUTRO + 1.0 + i * 0.25, 0.05, 0.25)

# ---------- mix: duck the music under the voices ----------
duck = np.ones(N)
for v in TL["voices"]:
    a, b = v["at"] - 0.08, v["at"] + TL["durations"][v["id"]] + 0.25
    i0, i1 = int(a * SR), int(b * SR)
    duck[max(0, i0) : i1] = 0.42
duck = smooth(duck, int(0.12 * SR))  # soft in and out
L *= duck
R *= duck
mix = np.stack([L + FX_L, R + FX_R])
fade = np.ones(N)
fade[-int(1.2 * SR) :] = np.linspace(1, 0, int(1.2 * SR)) ** 1.6
mix *= fade
mix = np.tanh(mix * 1.2) / np.tanh(1.2)
mix *= 0.6 / np.max(np.abs(mix))  # headroom: the voices go on top in the video
out = (mix.T * 32767).astype(np.int16)
dest = VIDEO / "public" / "audio" / "music.wav"
with wave.open(str(dest), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(out.tobytes())
print("wrote", dest, f"{LEN:.0f}s")
