"""The trailer's soundtrack, voices included: 80 s of D minor at 120 BPM.

Reads src/trailer.json (scenes, marks, when each line is spoken) and the lines made by
trailer_voices.py; writes public/audio/trailer/mix.wav, the only audio the trailer plays.

    ..\\.venv\\Scripts\\python tools\\trailer_music.py
"""

import json
import wave
from functools import cache
from pathlib import Path

import numpy as np

VIDEO = Path(__file__).resolve().parents[1]
TL = json.loads((VIDEO / "src" / "trailer.json").read_text(encoding="utf-8"))
AUDIO = VIDEO / "public" / "audio" / "trailer"
SR = 44100
LEN = float(TL["seconds"])
N = int(SR * LEN)
BEAT = 60 / TL["bpm"]
BAR = 4 * BEAT
SC = TL["scenes"]
MK = TL["marks"]
rng = np.random.default_rng(7)

# buses: music (ducked under voices, tape-stopped), fx (not ducked), the reverb send, voices
BUS = {k: np.zeros((2, N)) for k in ("music", "pump", "fx", "verb", "voice")}


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def ts(dur):
    return np.arange(int(dur * SR)) / SR


def add(sig, t, gain=1.0, pan=0.0, bus="music", send=0.0):
    sig = np.asarray(sig, dtype=float)
    if sig.ndim == 1:
        sig = np.stack([sig * np.sqrt(0.5 * (1 - pan)), sig * np.sqrt(0.5 * (1 + pan))]) * 1.414
    i = int(round(t * SR))
    if i >= N or i + sig.shape[1] <= 0:
        return
    if i < 0:
        sig, i = sig[:, -i:], 0
    sig = sig[:, : N - i] * gain
    BUS[bus][:, i : i + sig.shape[1]] += sig
    if send:
        BUS["verb"][:, i : i + sig.shape[1]] += sig * send


def spectral(sig, gain_fn):
    """Filter by multiplying the spectrum: gain_fn(freqs in Hz) -> gains."""
    n = len(sig)
    f = np.fft.rfftfreq(n, 1 / SR)
    return np.fft.irfft(np.fft.rfft(sig) * gain_fn(f), n)


def lowpass(fc, order=2):
    return lambda f: 1 / np.sqrt(1 + (f / fc) ** (2 * order))


def highpass(fc, order=2):
    return lambda f: 1 / np.sqrt(1 + (fc / np.maximum(f, 1e-3)) ** (2 * order))


def bandpass(lo, hi, order=2):
    return lambda f: lowpass(hi, order)(f) * highpass(lo, order)(f)


def sweep(sig, fn_at, block=2048):
    """A filter that moves: fn_at(seconds) gives the gain function for each block (overlap-add)."""
    hop = block // 2
    win = np.hanning(block)
    out = np.zeros(len(sig) + block)
    padded = np.concatenate([sig, np.zeros(block)])
    f = np.fft.rfftfreq(block, 1 / SR)
    for s in range(0, len(sig), hop):
        seg = padded[s : s + block] * win
        out[s : s + block] += np.fft.irfft(np.fft.rfft(seg) * fn_at(s / SR)(f), block)
    return out[: len(sig)]


def env(t, a, d, total):
    return np.minimum(1, t / max(a, 1e-4)) * np.minimum(1, np.maximum(0, total - t) / max(d, 1e-4))


# ---------------------------------------------------------------- instruments


@cache
def saw_stack(m, dur, bright, voices=5, detune=0.12):
    """A supersaw: detuned band-limited saws, brightness as a gentle low-pass on the harmonics."""
    t = ts(dur)
    out = np.zeros((2, len(t)))
    for v in range(voices):
        cents = (v - (voices - 1) / 2) / ((voices - 1) / 2 or 1) * detune * 100
        f = hz(m) * 2 ** (cents / 1200)
        ph = rng.uniform(0, 2 * np.pi)
        s = np.zeros(len(t))
        for h in range(1, int(min(48, 16000 / f)) + 1):
            g = (1 / h) / np.sqrt(1 + (h * f / bright) ** 4)
            if g < 0.002:
                break
            s += g * np.sin(2 * np.pi * h * f * t + ph * h)
        pan = (v - (voices - 1) / 2) / ((voices - 1) / 2 or 1) * 0.8
        out[0] += s * np.sqrt(0.5 * (1 - pan))
        out[1] += s * np.sqrt(0.5 * (1 + pan))
    return out / voices


def pad(notes, dur, bright=2200, gain=1.0):
    out = sum(saw_stack(m, dur, bright) for m in notes) / len(notes) ** 0.6
    t = ts(dur)
    return out * env(t, 0.35, 0.6, dur) * gain


@cache
def pluck(m, bright=3000, dur=0.32):
    t = ts(dur)
    f = hz(m)
    s = np.zeros(len(t))
    for h in range(1, int(min(30, 15000 / f)) + 1):
        decay = np.exp(-t * (6 + 2.2 * h * f / bright * 10))
        s += (1 / h) * np.sin(2 * np.pi * h * f * t) * decay
    s += 0.5 * np.sin(2 * np.pi * f * 1.005 * t) * np.exp(-t * 7)
    return s * env(t, 0.002, 0.03, dur)


@cache
def lead_note(m, dur):
    t = ts(dur)
    f = hz(m)
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t) * np.minimum(1, t / 0.25)
    ph = 2 * np.pi * np.cumsum(f * vib) / SR
    s = sum((1 / h) * np.sin(h * ph) / np.sqrt(1 + (h * f / 2600) ** 4) for h in range(1, 24))
    s2 = sum(
        (1 / h) * np.sin(h * ph * 1.006) / np.sqrt(1 + (h * f / 2600) ** 4) for h in range(1, 24)
    )
    return np.stack([s, s2]) * env(t, 0.01, 0.08, dur) * (0.7 + 0.3 * np.exp(-t * 3))


@cache
def bass_note(m, dur):
    t = ts(dur)
    f = hz(m)
    s = (
        np.sin(2 * np.pi * f * t)
        + 0.45 * np.sin(2 * np.pi * 2 * f * t)
        + 0.2 * np.sin(2 * np.pi * 3 * f * t)
    )
    return np.tanh(1.6 * s) * env(t, 0.004, 0.05, dur) * (0.75 + 0.25 * np.exp(-t * 8))


@cache
def kick(punch=1.0):
    t = ts(0.42)
    f = 46 + 130 * np.exp(-t / 0.03) * punch
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.22)
    click = rng.standard_normal(len(t)) * np.exp(-t / 0.002) * 0.3
    return np.tanh(1.8 * (body + click))


@cache
def clap():
    t = ts(0.35)
    no = rng.standard_normal(len(t))
    e = np.zeros(len(t))
    for d in (0.0, 0.011, 0.022):
        e += np.where(t >= d, np.exp(-(t - d) / 0.008), 0) * (1 if d < 0.02 else 0)
    e += np.where(t >= 0.03, np.exp(-(t - 0.03) / 0.12), 0)
    return spectral(no * e, bandpass(900, 6000)) * 1.6


@cache
def hat(open_=False):
    t = ts(0.3 if open_ else 0.07)
    no = rng.standard_normal(len(t))
    return spectral(no, highpass(7000, 3)) * np.exp(-t / (0.09 if open_ else 0.015))


@cache
def snare():
    t = ts(0.25)
    no = spectral(rng.standard_normal(len(t)), bandpass(1500, 9000))
    body = np.sin(2 * np.pi * (190 + 60 * np.exp(-t / 0.01)) * t) * np.exp(-t / 0.05)
    return no * np.exp(-t / 0.07) * 0.8 + body * 0.6


@cache
def boom(dur=2.5, f0=55, f1=28):
    """A trailer hit: a falling sub, a burst of noise and a long tail."""
    t = ts(dur)
    f = f1 + (f0 - f1) * np.exp(-t / 0.4)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / (dur / 3))
    no = spectral(rng.standard_normal(len(t)), lowpass(2500)) * np.exp(-t / 0.25)
    return np.tanh(1.5 * sub) + 0.35 * no


@cache
def crash(dur=3.0):
    t = ts(dur)
    no = np.stack([rng.standard_normal(len(t)), rng.standard_normal(len(t))])
    no = np.stack([spectral(c, highpass(4000, 2)) for c in no])
    return no * np.exp(-t / 0.9) * env(t, 0.002, 0.3, dur)


def riser(dur, lo=300, hi=9000, pitch=(48, 72)):
    t = ts(dur)
    k = t / dur
    no = rng.standard_normal(len(t))
    no = sweep(
        no,
        lambda s: bandpass(lo * (hi / lo) ** (s / dur) * 0.6, lo * (hi / lo) ** (s / dur) * 1.6, 2),
    )
    f = hz(pitch[0]) * (hz(pitch[1]) / hz(pitch[0])) ** k
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.25
    return (no + tone) * k**2.2 * env(t, 0.01, 0.02, dur)


def reverse_swell(dur):
    c = crash(dur)[:, ::-1]
    t = ts(dur)
    return c * (t / dur) ** 1.5


def whoosh(dur=0.6, peak=0.7):
    t = ts(dur)
    k = t / dur
    no = rng.standard_normal(len(t))
    no = sweep(no, lambda s: bandpass(400 + 5000 * (s / dur), 1200 + 9000 * (s / dur)))
    shape = np.where(k < peak, (k / peak) ** 2, ((1 - k) / (1 - peak)) ** 1.5)
    return no * shape


def chime(notes, gap=0.09, ring=1.4):
    out = np.zeros(int(SR * (gap * len(notes) + ring)))
    for i, m in enumerate(notes):
        t = ts(ring)
        s = np.sin(2 * np.pi * hz(m) * t) + 0.35 * np.sin(2 * np.pi * hz(m) * 2.76 * t) * np.exp(
            -t / 0.15
        )
        s *= np.minimum(1, t / 0.002) * np.exp(-t / 0.45)
        j = int(i * gap * SR)
        out[j : j + len(s)] += s
    return out


def tick(f=3000):
    t = ts(0.025)
    return np.sin(2 * np.pi * f * t) * np.exp(-t / 0.004)


def glitch(dur=0.35):
    t = ts(dur)
    s = np.sign(np.sin(2 * np.pi * (80 + 1400 * rng.random()) * t))
    s *= (rng.random(len(t)) > 0.4).astype(float)
    return spectral(s, bandpass(300, 7000)) * np.exp(-t / 0.15)


# ---------------------------------------------------------------- harmony

CHORDS = {  # D minor: i  VI  III  VII
    "Dm": ([57, 62, 65, 69], 38),
    "Bb": ([58, 62, 65, 70], 34),
    "F": ([57, 60, 65, 69], 41),
    "C": ([55, 60, 64, 67], 36),
}
PROG = ["Dm", "Bb", "F", "C"]


def chord_at(t, start=12.0):
    return PROG[int((t - start) // BAR) % 4]


# lead motif in eighths over the 4 chords ("." = rest, "-" = hold)
LEAD = [
    "74 . 77 76 74 - 69 .",
    "77 . 74 . 70 - 72 74",
    "72 . 69 . 77 76 72 .",
    "76 . 79 . 76 74 72 -",
]


def place_lead(t0, t1, gain=0.11):
    t = t0
    bar = 0
    while t < t1 - 1e-6:
        steps = LEAD[bar % 4].split()
        i = 0
        while i < len(steps):
            s = steps[i]
            if s not in (".", "-"):
                n = 1
                while i + n < len(steps) and steps[i + n] == "-":
                    n += 1
                at = t + i * BEAT / 2
                if at < t1:
                    add(lead_note(int(s), n * BEAT / 2 * 0.95), at, gain, bus="pump", send=0.35)
                i += n
            else:
                i += 1
        bar += 1
        t += BAR


def groove(t0, t1, *, kicks=True, claps=True, hats=True, sixteenths=False, arp=True, bass=True,
           pads=True, pad_gain=0.16, start=12.0):  # fmt: skip
    """The main beat from t0 to t1 on the bar grid that starts at `start`."""
    t = t0
    while t < t1 - 1e-6:
        name = chord_at(t, start)
        notes, root = CHORDS[name]
        bar_end = min(t + BAR, t1)
        if pads:
            add(pad(notes, bar_end - t + 0.3, 2400, pad_gain), t, 1.0, bus="pump", send=0.25)
        for b in range(4):
            at = t + b * BEAT
            if at >= t1:
                break
            if kicks:
                add(kick(), at, 0.95)
            if claps and b in (1, 3):
                add(clap(), at, 0.32, 0.05, send=0.2)
            if hats:
                add(hat(open_=True), at + BEAT / 2, 0.11, 0.25)
                if sixteenths:
                    for q in (0.25, 0.75):
                        add(hat(), at + q * BEAT, 0.07, -0.2)
            if bass:
                for q, step in ((0.5, 0), (0.75, 12)):
                    if at + q * BEAT < t1:
                        add(bass_note(root + step, BEAT / 4 * 0.9), at + q * BEAT, 0.3)
        if arp:
            seq = [
                notes[0] + 12,
                notes[1] + 12,
                notes[2] + 12,
                notes[3] + 12,
                notes[2] + 12,
                notes[1] + 12,
            ]
            for q in range(16):
                at = t + q * BEAT / 4
                if at < t1:
                    add(
                        pluck(seq[q % len(seq)], 2200 + 1800 * (q % 4 == 0)),
                        at,
                        0.07,
                        (-0.4, 0.4)[q % 2],
                        bus="pump",
                        send=0.3,
                    )
        t += BAR


def hit(at, big=1.0, stab=None):
    add(boom(), at, 0.55 * big, bus="fx")
    add(crash(), at, 0.16 * big, bus="fx", send=0.3)
    add(kick(1.3), at, 0.9 * big, bus="fx")
    if stab:
        add(
            pad(CHORDS[stab][0] + [CHORDS[stab][0][0] - 12], 1.6, 4000, 0.5),
            at,
            0.45 * big,
            bus="fx",
            send=0.5,
        )


# ---------------------------------------------------------------- the score

# 1. cold open: a drone, the wake chime, three low hits under the words, a riser, the vacuum
t = ts(8.0)
drone = (
    np.stack([spectral(rng.standard_normal(len(t)), bandpass(60, 400)) for _ in range(2)]) * 0.05
)
add(drone * np.minimum(1, t / 2.0) * np.minimum(1, (7.6 - t).clip(0) / 0.3), 0.0)
add(pad([50, 57], 7.6, 700, 0.5), 0.2, 0.5, send=0.4)
add(pad([74, 81], 5.0, 5000, 0.12), 2.6, 0.4, send=0.6)
add(chime([81, 86, 93], 0.08), MK["wake"], 0.12, bus="fx", send=0.6)
for at in (3.6, 4.2, 4.9):
    add(boom(1.6, 48, 30), at, 0.32, bus="fx")
    add(tick(1800), at, 0.12, bus="fx", send=0.5)
add(boom(2.0, 70, 30), MK["untilNow"], 0.5, bus="fx")
add(chime([74, 81], 0.0, 1.8), MK["untilNow"], 0.08, bus="fx", send=0.7)
add(riser(1.6), 6.4, 0.5, bus="fx")
add(reverse_swell(0.5), MK["vacuum"], 0.6, bus="fx")

# 2. the drop: the logo; half-time, then a fill
hit(8.0, 1.3, "Dm")
add(pad(CHORDS["Dm"][0], 2.2, 2600, 0.2), 8.0, 1.0, bus="pump", send=0.35)
add(pad(CHORDS["Bb"][0], 2.2, 2600, 0.2), 10.0, 1.0, bus="pump", send=0.35)
add(bass_note(38, 1.9), 8.0, 0.32)
add(bass_note(34, 1.9), 10.0, 0.32)
for at in (8.0, 9.25, 10.0, 10.75):
    add(kick(), at, 0.9)
for at in (9.0, 11.0):
    add(clap(), at, 0.35, send=0.3)
for q in range(8):
    add(snare(), 11.0 + q * BEAT / 4 + (0.0 if q < 4 else 0), 0.08 + 0.03 * q, (-0.2, 0.2)[q % 2])
add(riser(1.0, 800, 12000, (60, 84)), 11.0, 0.35, bus="fx")
add(whoosh(0.8, 0.85), 11.2, 0.25, bus="fx")

# 3. the groove: say it, movie mode, home, watch, codoh, teach
groove(12.0, 45.5)
for i in range(8):  # the reel ticks on every beat
    add(tick(2600 + 200 * (i % 2)), 12.0 + i * BEAT, 0.18, 0.2, bus="fx")
add(chime([81, 86], 0.06), MK["reelLand"], 0.06, bus="fx")
hit(MK["letterbox"], 0.9, "Bb")
add(crash(), SC["home"][0], 0.1, bus="fx", send=0.2)
add(whoosh(0.7), SC["watch"][0] - 0.5, 0.3, bus="fx")
for i in range(14):  # typing into the form
    add(tick(4200 + 300 * (i % 3)), MK["formTyped"][0] + i * 0.07, 0.07, -0.3, bus="fx")
add(glitch(0.3), MK["formError"], 0.22, bus="fx")
hit(SC["codoh"][0], 1.0, "Dm")
add(chime([86, 93], 0.07), MK["testsPass"], 0.1, bus="fx", send=0.5)
add(crash(), MK["testsPass"], 0.12, bus="fx", send=0.3)
add(whoosh(0.7), SC["teach"][0] - 0.5, 0.3, bus="fx")

# 4. the interrupt: thin out under the long answer, then "Wait." stops the tape
CUT = MK["cut"]
RESTART = MK["restart"]
groove(45.5, CUT + 0.6, claps=False, hats=False, arp=False, start=12.0, pad_gain=0.12)
add(glitch(0.45), CUT + 0.02, 0.3, bus="fx")
add(riser(1.0, 500, 11000, (55, 79)), RESTART, 0.4, bus="fx")
for q in range(8):
    add(snare(), RESTART + 0.5 + q * BEAT / 8, 0.05 + 0.025 * q, bus="fx")

# 5. memory, phone (with the lead), stats, the tunnel
hit(SC["memory"][0], 0.9)
groove(SC["memory"][0], SC["stats"][0], sixteenths=True, start=12.5)
add(whoosh(0.8), SC["phone"][0] - 0.6, 0.3, bus="fx")
add(crash(), SC["phone"][0], 0.12, bus="fx", send=0.3)
place_lead(SC["phone"][0] + 0.0, SC["stats"][0], 0.1)
for at in (MK["phoneScreen"], MK["phoneCodoh"]):
    add(whoosh(0.5, 0.8), at - 0.35, 0.2, bus="fx")
for i, at in enumerate(MK["stats"]):  # a slam per number
    hit(at, 0.75, ("Bb", "Bb", "C", "C")[i])
    for q in range(4):
        add(hat(), at + 0.5 + q * BEAT / 4, 0.05, 0.3)
add(reverse_swell(0.5), SC["tunnel"][0] - 0.5, 0.5, bus="fx")
hit(SC["tunnel"][0], 0.9, "Dm")
groove(SC["tunnel"][0], SC["finale"][0], sixteenths=True, start=SC["tunnel"][0])
place_lead(SC["tunnel"][0], SC["finale"][0], 0.09)
add(riser(2.0, 300, 14000, (48, 84)), 70.0, 0.55, bus="fx")
for q in range(16):  # the roll speeds up into the logo
    at = MK["roll"] + 1.0 * (1 - (1 - q / 16) ** 1.6)
    add(snare(), at, 0.06 + 0.012 * q, (-0.2, 0.2)[q % 2], bus="fx")

# 6. the finale: a big Bb, then C, then D minor rings out under "Hey Abdoh" and the chime
L0 = MK["logo"]
hit(L0, 1.4, "Bb")
add(pad(CHORDS["Bb"][0] + [46], 2.4, 3000, 0.28), L0, 1.0, send=0.5)
add(bass_note(34, 2.0), L0, 0.35)
add(pad(CHORDS["C"][0] + [48], 2.4, 3000, 0.26), L0 + 2.0, 1.0, send=0.5)
add(bass_note(36, 2.0), L0 + 2.0, 0.33)
add(kick(), L0 + 2.0, 0.7)
add(pad([50, 57, 62, 64, 69, 74], 6.0, 2600, 0.3), L0 + 4.0, 1.0, send=0.6)
add(bass_note(38, 4.0), L0 + 4.0, 0.3)
add(kick(1.2), L0 + 4.0, 0.8)
add(chime([81, 86, 93], 0.08), MK["chime"], 0.14, bus="fx", send=0.7)
add(boom(3.0, 50, 26), MK["chime"], 0.5, bus="fx")

# ---------------------------------------------------------------- the voices

voice_mask = np.zeros(N)
for v in TL["voices"]:
    with wave.open(str(AUDIO / f"{v['id']}.wav"), "rb") as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float) / 32768
    if rate != SR:  # resample (linear is fine for speech)
        x = np.interp(np.arange(int(len(x) * SR / rate)) * rate / SR, np.arange(len(x)), x)
    x = x / (np.max(np.abs(x)) + 1e-9) * 0.82
    if "cut" in v:  # cut off mid-word, as when you talk over it
        n = int((v["cut"] - v["at"]) * SR)
        x = x[:n] * np.concatenate(
            [np.ones(max(0, n - int(0.05 * SR))), np.linspace(1, 0, min(n, int(0.05 * SR)))]
        )
    who_abdoh = v["id"].startswith("a_")
    add(x, v["at"], 1.0, 0.0, bus="voice", send=0.12 if who_abdoh else 0.04)
    a, b = int((v["at"] - 0.06) * SR), int((v["at"] + len(x) / SR + 0.15) * SR)
    voice_mask[max(0, a) : b] = 1

# ---------------------------------------------------------------- mix


def smooth(x, n):
    k = np.ones(n) / n
    return np.convolve(x, k, mode="same")


# sidechain: everything on the pump bus ducks under each kick of the groove
pump = np.ones(N)
kt = ts(0.45)
shape = 1 - 0.7 * np.exp(-kt / 0.09) * np.minimum(1, kt / 0.004)
for spans in ((12.0, 45.5), (SC["memory"][0], SC["stats"][0]), (SC["tunnel"][0], SC["finale"][0])):
    at = spans[0]
    while at < spans[1] - 1e-6:
        i = int(at * SR)
        j = min(N, i + len(shape))
        pump[i:j] = np.minimum(pump[i:j], shape[: j - i])
        at += BEAT
BUS["music"] += BUS["pump"] * pump

# "Wait.": the tape stops over 0.4 s, then nothing until the restart
i0 = int(CUT * SR)
stop = int(0.42 * SR)
rate = np.linspace(1, 0, stop) ** 1.3
pos = i0 + np.cumsum(rate)
for c in range(2):
    seg = np.interp(pos, np.arange(N), BUS["music"][c])
    BUS["music"][c, i0 : i0 + stop] = seg * np.linspace(1, 0.2, stop)
    BUS["music"][c, i0 + stop : int(RESTART * SR)] = 0
    BUS["verb"][c, i0 + stop : int((RESTART - 0.3) * SR)] *= 0.15

# the reverb: a stereo noise tail, by FFT convolution
ir_t = ts(2.6)
ir = np.stack([spectral(rng.standard_normal(len(ir_t)), lowpass(6000)) for _ in range(2)])
ir *= np.exp(-ir_t / 0.55) * 0.02
ir[:, : int(0.012 * SR)] = 0  # a little pre-delay
size = 1 << int(np.ceil(np.log2(N + len(ir_t))))
wet = np.stack(
    [
        np.fft.irfft(np.fft.rfft(BUS["verb"][c], size) * np.fft.rfft(ir[c], size), size)[:N]
        for c in range(2)
    ]
)

duck = 1 - 0.55 * np.clip(smooth(voice_mask, int(0.1 * SR)), 0, 1)
music = (BUS["music"] + wet * 0.8) * duck
music = np.stack([spectral(c, highpass(30, 2)) for c in music])
mix = music * 0.9 + BUS["fx"] * 0.85 + BUS["voice"] * 1.25

fade = np.ones(N)
fade[-int(1.8 * SR) :] = np.linspace(1, 0, int(1.8 * SR)) ** 1.5
mix *= fade
mix = mix / (np.percentile(np.abs(mix), 99.9) + 1e-9) * 0.8
mix = np.tanh(mix * 1.25) * 0.97  # a soft limiter: never past 0.97
out = (mix.T * 32767).astype(np.int16)
AUDIO.mkdir(parents=True, exist_ok=True)
with wave.open(str(AUDIO / "mix.wav"), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(out.tobytes())
print("wrote", AUDIO / "mix.wav", f"{LEN:.0f}s, peak {np.max(np.abs(mix)):.2f}")
