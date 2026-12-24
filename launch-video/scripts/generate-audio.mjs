/**
 * Procedural 48kHz stereo soundtrack + frame-locked SFX generator for Codoh Launch Video.
 *
 * Exact timing: 120 BPM @ 60 fps => 1 beat = 0.5s (30f), 1 bar = 2.0s (120f), 30 bars = 60.0s (3600f).
 * Key: D minor / F major (Dm9 -> Bbmaj9 -> Fmaj9 -> Csus4/C).
 * Outputs: public/audio/soundtrack.mp3 (and .wav intermediate removed after encoding).
 */

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = path.resolve(__dirname, "../public/audio");
fs.mkdirSync(OUT_DIR, { recursive: true });

const SR = 48000;
const DURATION = 60.0;
const TOTAL_SAMPLES = Math.floor(SR * DURATION);
const BPM = 120;
const BEAT = 60 / BPM; // 0.5s
const BAR = BEAT * 4; // 2.0s

const L = new Float64Array(TOTAL_SAMPLES);
const R = new Float64Array(TOTAL_SAMPLES);
const REV_L = new Float64Array(TOTAL_SAMPLES);
const REV_R = new Float64Array(TOTAL_SAMPLES);

// Deterministic PRNG for noise & micro-humanization
let seed = 421337;
function rand() {
  seed = (seed * 1664525 + 1013904223) >>> 0;
  return seed / 4294967296;
}
function whiteNoise() {
  return rand() * 2 - 1;
}

function midiToFreq(m) {
  return 440 * Math.pow(2, (m - 69) / 12);
}

// Soft mix helper with stereo panning (-1..1) and optional reverb send
function addSample(idx, val, pan = 0, revSend = 0) {
  if (idx < 0 || idx >= TOTAL_SAMPLES) return;
  const angle = (pan + 1) * 0.25 * Math.PI;
  const gL = Math.cos(angle);
  const gR = Math.sin(angle);
  L[idx] += val * gL;
  R[idx] += val * gR;
  if (revSend > 0) {
    REV_L[idx] += val * gL * revSend;
    REV_R[idx] += val * gR * revSend;
  }
}

// 1. Warm lush polyphonic pad note (detuned warm triangle + sine harmonics + gentle LP)
function addPadNote(startTime, dur, midi, amp, pan = 0, rev = 0.55) {
  const f = midiToFreq(midi);
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor((dur + 1.2) * SR);
  const att = Math.min(0.65, dur * 0.28);
  const rel = 1.1;
  let lp = 0;
  const detune1 = f * 1.0035;
  const detune2 = f * 0.9965;
  const phaseOff1 = rand() * Math.PI * 2;
  const phaseOff2 = rand() * Math.PI * 2;

  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    let env;
    if (t < att) {
      env = 0.5 - 0.5 * Math.cos((t / att) * Math.PI);
    } else if (t < dur) {
      env = 1.0;
    } else {
      const rt = (t - dur) / rel;
      env = Math.max(0, Math.exp(-rt * 3.4));
    }
    if (env < 1e-4) continue;

    // Subtle slow breathing LFO
    const lfo = 0.88 + 0.12 * Math.sin(2 * Math.PI * 0.35 * t + phaseOff1);
    const s1 = Math.sin(2 * Math.PI * f * t);
    const s2 = Math.sin(2 * Math.PI * detune1 * t + phaseOff1);
    const s3 = Math.sin(2 * Math.PI * detune2 * t + phaseOff2);
    // Gentle 2nd & 3rd harmonic warmth
    const h2 = 0.22 * Math.sin(4 * Math.PI * f * t + 0.3);
    const h3 = 0.08 * Math.sin(6 * Math.PI * f * t + 0.7);
    const raw = (s1 * 0.45 + s2 * 0.28 + s3 * 0.28 + h2 + h3) * lfo;

    // One-pole smooth lowpass
    const cutoff = 0.06 + 0.08 * env;
    lp += cutoff * (raw - lp);
    addSample(idx, lp * env * amp, pan, rev);
  }
}

// 2. Silky glassy synth pluck / arpeggio note
function addPluck(startTime, midi, amp, pan = 0, decay = 0.34, rev = 0.45) {
  const f = midiToFreq(midi);
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor((decay * 4.5) * SR);
  let lp = 0;
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const attack = Math.min(1, t / 0.004);
    const env = attack * Math.exp(-t / decay);
    if (env < 1e-4) break;
    const bright = Math.exp(-t / (decay * 0.35));
    const sig =
      Math.sin(2 * Math.PI * f * t) * 0.65 +
      Math.sin(4 * Math.PI * f * t) * 0.28 * bright +
      Math.sin(6 * Math.PI * f * t) * 0.12 * bright +
      Math.sin(8 * Math.PI * f * t) * 0.05 * bright;
    const alpha = 0.08 + 0.45 * bright;
    lp += alpha * (sig - lp);
    addSample(idx, lp * env * amp, pan, rev);
  }
}

// 3. Clean warm sub-bass synth
function addBass(startTime, dur, midi, amp) {
  const f = midiToFreq(midi);
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor((dur + 0.12) * SR);
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const att = Math.min(1, t / 0.015);
    const rel = t > dur ? Math.exp(-(t - dur) / 0.05) : 1;
    const env = att * rel * (0.75 + 0.25 * Math.exp(-t / 0.18));
    // Sidechain ducking against 120 BPM quarter-note pulse
    const beatPhase = ((startTime + t) % BEAT) / BEAT;
    const duck = 0.55 + 0.45 * Math.min(1, beatPhase / 0.22);
    const sig =
      Math.sin(2 * Math.PI * f * t) * 0.8 +
      Math.sin(4 * Math.PI * f * t) * 0.18 +
      Math.sin(6 * Math.PI * f * t) * 0.05;
    addSample(idx, sig * env * duck * amp, 0, 0.05);
  }
}

// 4. Tight modern electronic kick
function addKick(startTime, amp = 0.46) {
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor(0.28 * SR);
  let phase = 0;
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const freq = 46 + 118 * Math.exp(-t * 38);
    phase += (2 * Math.PI * freq) / SR;
    const env = Math.min(1, t / 0.0025) * Math.exp(-t * 14);
    const click = Math.exp(-t * 220) * Math.sin(2 * Math.PI * 1900 * t) * 0.18;
    const sig = Math.tanh((Math.sin(phase) * env + click) * 1.3);
    addSample(idx, sig * amp, 0, 0.02);
  }
}

// 5. Crisp soft rim / snare snap
function addSnap(startTime, amp = 0.17, pan = 0.05) {
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor(0.16 * SR);
  let hp = 0;
  let prev = 0;
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const env = Math.min(1, t / 0.002) * Math.exp(-t * 26);
    const raw = whiteNoise();
    hp = 0.86 * (hp + raw - prev);
    prev = raw;
    const body = Math.sin(2 * Math.PI * 220 * t) * Math.exp(-t * 45) * 0.45;
    addSample(idx, (hp * 0.65 + body) * env * amp, pan, 0.25);
  }
}

// 6. Silky closed hi-hat
function addHat(startTime, amp = 0.06, open = false, pan = -0.15) {
  const s0 = Math.floor(startTime * SR);
  const dur = open ? 0.14 : 0.045;
  const n = Math.floor(dur * SR);
  let hp = 0;
  let prev = 0;
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const env = Math.min(1, t / 0.001) * Math.exp(-t / (open ? 0.05 : 0.012));
    const raw = whiteNoise();
    hp = 0.92 * (hp + raw - prev);
    prev = raw;
    addSample(idx, hp * env * amp, pan, 0.12);
  }
}

// 7. Cinematic sub-drop impact
function addSubDrop(startTime, amp = 0.55) {
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor(1.4 * SR);
  let phase = 0;
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const freq = 34 + 68 * Math.exp(-t * 5.2);
    phase += (2 * Math.PI * freq) / SR;
    const env = Math.min(1, t / 0.008) * Math.exp(-t * 2.2);
    const sig = Math.sin(phase) * env;
    addSample(idx, sig * amp, 0, 0.2);
  }
}

// 8. Pneumatic wave whoosh (filtered noise + soft sine sweep)
function addWaveWhoosh(centerTime, dur = 0.65, amp = 0.18, panStart = -0.5, panEnd = 0.5, riseHz = 1100) {
  const startTime = Math.max(0, centerTime - dur * 0.55);
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor(dur * SR);
  let bp = 0;
  let lp = 0;
  let phase = 0;
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const u = i / n;
    const env = Math.sin(u * Math.PI) ** 1.6;
    const pan = panStart + (panEnd - panStart) * u;
    const cutoff = 0.02 + 0.18 * (Math.sin(u * Math.PI) ** 2);
    const raw = whiteNoise();
    lp += cutoff * (raw - lp);
    bp += cutoff * 0.5 * (lp - bp);
    const noiseBand = lp - bp;
    const freq = 220 + riseHz * Math.sin(u * Math.PI * 0.85);
    phase += (2 * Math.PI * freq) / SR;
    const shimmer = Math.sin(phase) * 0.18;
    addSample(idx, (noiseBand * 0.95 + shimmer) * env * amp, pan, 0.5);
  }
}

// 9. Crystalline harmonic chime (for logo split, AGREED, Allow, Finale)
function addChime(startTime, midis, amp = 0.16, stagger = 0.045) {
  midis.forEach((m, idx) => {
    const t0 = startTime + idx * stagger;
    const f = midiToFreq(m);
    const s0 = Math.floor(t0 * SR);
    const n = Math.floor(1.8 * SR);
    const pan = ((idx / Math.max(1, midis.length - 1)) - 0.5) * 0.7;
    for (let i = 0; i < n; i++) {
      const pos = s0 + i;
      if (pos >= TOTAL_SAMPLES) break;
      const t = i / SR;
      const env = Math.min(1, t / 0.005) * Math.exp(-t * 2.5);
      const sig =
        Math.sin(2 * Math.PI * f * t) * 0.7 +
        Math.sin(4 * Math.PI * f * t) * 0.2 * Math.exp(-t * 5) +
        Math.sin(6 * Math.PI * f * t) * 0.1 * Math.exp(-t * 8);
      addSample(pos, sig * env * amp, pan, 0.65);
    }
  });
}

// 10. Crisp Apple/Linear tactile UI click
function addUiClick(startTime, amp = 0.22, pitch = 1400, pan = 0) {
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor(0.032 * SR);
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const env = Math.min(1, t / 0.0008) * Math.exp(-t * 165);
    const sig =
      Math.sin(2 * Math.PI * pitch * t) * 0.6 +
      Math.sin(2 * Math.PI * (pitch * 1.7) * t) * 0.25 +
      whiteNoise() * 0.15 * Math.exp(-t * 240);
    addSample(idx, sig * env * amp, pan, 0.12);
  }
}

// 11. Subtle keystroke burst for typed prompts
function addTyping(startTime, count, interval = 0.048, amp = 0.055) {
  for (let k = 0; k < count; k++) {
    const t = startTime + k * interval + (rand() - 0.5) * 0.008;
    const pitch = 1600 + rand() * 550;
    addUiClick(t, amp, pitch, (rand() - 0.5) * 0.25);
  }
}

// 12. Soaring warm lead synth note
function addLeadNote(startTime, dur, midi, amp = 0.11, pan = 0.1) {
  const f = midiToFreq(midi);
  const s0 = Math.floor(startTime * SR);
  const n = Math.floor((dur + 0.5) * SR);
  let lp = 0;
  for (let i = 0; i < n; i++) {
    const idx = s0 + i;
    if (idx >= TOTAL_SAMPLES) break;
    const t = i / SR;
    const att = Math.min(1, t / 0.03);
    const env = t < dur ? att : Math.exp(-(t - dur) / 0.18);
    if (env < 1e-4) break;
    const vib = 1 + 0.0025 * Math.sin(2 * Math.PI * 5.2 * t);
    const sig =
      Math.sin(2 * Math.PI * f * vib * t) * 0.65 +
      Math.sin(4 * Math.PI * f * vib * t) * 0.25 +
      Math.sin(2 * Math.PI * f * 0.5 * t) * 0.15;
    lp += 0.18 * (sig - lp);
    addSample(idx, lp * env * amp, pan, 0.55);
  }
}

// =========================================================================
// MUSICAL COMPOSITION — 30 BARS @ 120 BPM (60.0s)
// Progression cycle: Dm9 (50,57,60,64,69) -> Bbmaj9 (46,53,57,60,65) ->
//                    Fmaj9 (53,57,60,64,67) -> Csus4/C (48,55,60,62,67)
// =========================================================================

const CHORDS = [
  { root: 38, notes: [50, 57, 60, 64, 69], arp: [62, 65, 69, 72, 76, 72, 69, 65] }, // Dm9
  { root: 34, notes: [46, 53, 57, 60, 65], arp: [58, 62, 65, 69, 72, 69, 65, 62] }, // Bbmaj9
  { root: 41, notes: [53, 57, 60, 64, 67], arp: [60, 64, 67, 72, 76, 72, 67, 64] }, // Fmaj9
  { root: 36, notes: [48, 55, 60, 62, 67], arp: [60, 62, 67, 72, 74, 72, 67, 62] }, // Csus2/9
];

for (let bar = 0; bar < 30; bar++) {
  const tBar = bar * BAR;
  const chord = CHORDS[bar % 4];
  const isFinale = bar >= 27;

  // --- PADS (continuous emotional backbone) ---
  if (bar < 29) {
    const padChord = bar === 27 ? CHORDS[2] : bar === 28 ? CHORDS[2] : chord;
    const padDur = bar === 28 ? 3.2 : BAR * 0.98;
    const padAmp = bar < 2 ? 0.055 : isFinale ? 0.075 : 0.065;
    padChord.notes.forEach((m, idx) => {
      const pan = ((idx / (padChord.notes.length - 1)) - 0.5) * 0.75;
      addPadNote(tBar, padDur, m, padAmp, pan, 0.6);
    });
  }

  // --- SUB BASS ---
  if (bar >= 2 && bar < 27) {
    // Breakdown bar 15 (t=30..32s, voice call intro): soft hold
    if (bar === 15) {
      addBass(tBar, BAR * 0.9, chord.root, 0.18);
    } else if (bar < 4) {
      addBass(tBar, BAR * 0.92, chord.root, 0.24);
    } else {
      // Modern pulsing bass pattern
      addBass(tBar, BEAT * 1.4, chord.root, 0.26);
      addBass(tBar + BEAT * 1.5, BEAT * 1.4, chord.root, 0.22);
      addBass(tBar + BEAT * 3.0, BEAT * 0.95, chord.root + (bar % 2 === 1 ? 2 : 0), 0.22);
    }
  } else if (bar === 27 || bar === 28) {
    addBass(tBar, BAR * 1.1, 41, 0.22); // F root resolution
  }

  // --- ARPEGGIO PLUCKS ---
  if (bar >= 4 && bar < 27) {
    const step = BEAT / 2; // 8th notes
    const arpAmp = bar === 15 ? 0.045 : bar >= 18 ? 0.088 : 0.072;
    for (let s = 0; s < 8; s++) {
      // Leave tiny breathing spaces for musicality
      if (bar === 15 && s % 2 === 1) continue;
      const m = chord.arp[s % chord.arp.length] + (bar >= 22 && s % 4 === 0 ? 12 : 0);
      const pan = Math.sin(s * 0.9 + bar) * 0.48;
      addPluck(tBar + s * step, m, arpAmp, pan, 0.26, 0.48);
    }
  }

  // --- DRUMS / GROOVE ---
  if (bar >= 4 && bar < 27) {
    const isBreakdown = bar === 15; // Bar 16 (0-indexed 15, t=30..32s): Voice Call breath
    if (!isBreakdown) {
      // Kick on 1, 2.5 (syncopated subtle), 3
      addKick(tBar, 0.44);
      addKick(tBar + BEAT * 2.0, 0.42);
      if (bar >= 8 && bar % 2 === 1) {
        addKick(tBar + BEAT * 3.5, 0.30);
      }
      // Crisp snap on 2 & 4
      addSnap(tBar + BEAT * 1.0, 0.16, 0.08);
      addSnap(tBar + BEAT * 3.0, 0.17, -0.08);
      // Silky 8th/16th hats
      for (let h = 0; h < 8; h++) {
        const accent = h % 2 === 1 ? 0.068 : 0.036;
        const open = h === 7 && bar % 2 === 1;
        addHat(tBar + h * (BEAT / 2), accent, open, h % 2 === 0 ? -0.18 : 0.2);
      }
    } else {
      // Gentle heartbeat pulse during Voice Call reveal
      addKick(tBar, 0.26);
      addHat(tBar + BEAT * 2, 0.04, true, 0.15);
    }
  }
}

// --- SOARING MELODY (Bars 18-26: Cloud, Phone, Git & Themes peak) ---
const MELODY = [
  // Bars 18-21 (36s - 44s)
  [36.0, 0.75, 81], // A5
  [36.75, 0.75, 79], // G5
  [37.5, 0.5, 77], // F5
  [38.0, 1.0, 76], // E5
  [39.0, 0.9, 74], // D5
  [40.0, 0.75, 81], // A5
  [40.75, 0.75, 84], // C6
  [41.5, 0.5, 81], // A5
  [42.0, 1.5, 79], // G5
  // Bars 22-25 (44s - 52s)
  [44.0, 0.75, 81], // A5
  [44.75, 0.75, 84], // C6
  [45.5, 0.5, 86], // D6
  [46.0, 1.0, 84], // C6
  [47.0, 0.9, 81], // A5
  [48.0, 0.75, 84], // C6
  [48.75, 0.75, 86], // D6
  [49.5, 0.5, 88], // E6
  [50.0, 1.6, 84], // C6
];
for (const [t, dur, m] of MELODY) {
  addLeadNote(t, dur, m, 0.075, 0.12);
}

// =========================================================================
// FRAME-LOCKED CINEMATIC SFX (matched to exact scene frame choreography!)
// =========================================================================

// Scene 1: The Split (0 - 8s, f=0..480)
addChime(0.25, [62, 69, 74], 0.10, 0.07); // Abdoh appears softly
addWaveWhoosh(2.6, 1.35, 0.24, -0.65, 0.65, 950); // Wave detaches & surges right
addSubDrop(4.0, 0.55); // f=240: CODOH { ~ } SPLIT IMPACT!
addChime(4.0, [65, 69, 72, 76, 81], 0.17, 0.035); // Radiant Fmaj9 logo chord

// Scene 2: All Your Agents (8 - 16s, f=480..960)
addWaveWhoosh(8.0, 0.7, 0.20, -0.5, 0.5, 1150);
// 4 agent cards fan out
addUiClick(8.5, 0.14, 1200, -0.5);
addUiClick(8.75, 0.14, 1380, -0.18);
addUiClick(9.0, 0.14, 1560, 0.18);
addUiClick(9.25, 0.14, 1740, 0.5);
// Desktop window converges + model switch pill
addWaveWhoosh(12.0, 0.65, 0.18, 0.4, -0.4, 900);
addChime(13.6, [69, 74, 76], 0.11, 0.04); // Seamless handoff pill

// Scene 3: Multi-Agent Orchestration & Debate (16 - 26s, f=960..1560)
addWaveWhoosh(16.0, 0.65, 0.19, -0.5, 0.5, 1100);
addTyping(16.4, 24, 0.055, 0.042); // Typing multi-model prompt
addUiClick(17.9, 0.18, 1500, 0.0); // Plan card snaps open
addUiClick(19.0, 0.13, 1250, -0.35); // Opus round 1
addUiClick(20.0, 0.13, 1480, 0.35); // GPT round 2
addChime(21.0, [69, 72, 76, 81], 0.15, 0.035); // AGREED!
addWaveWhoosh(22.2, 0.55, 0.16, 0.0, 0.0, 800); // Surges into Sonnet build
addChime(24.2, [74, 79, 81], 0.11, 0.03); // Tests pass: 21ms!

// Scene 4: Talk While It Works + Voice Call (26 - 34s, f=1560..2040)
addWaveWhoosh(26.0, 0.65, 0.19, -0.5, 0.5, 1100);
addUiClick(27.0, 0.14, 1400, -0.25); // Add to task
addUiClick(28.0, 0.14, 1600, 0.0); // Ask on the side
addUiClick(29.0, 0.14, 1800, 0.25); // Send after
addWaveWhoosh(30.0, 0.85, 0.22, -0.6, 0.6, 1300); // Wave bursts into Voice Call!
addChime(30.2, [64, 69, 76], 0.13, 0.05); // Call connected chime

// Scene 5: Cloud Tasks + Phone App (34 - 44s, f=2040..2640)
addWaveWhoosh(34.0, 0.7, 0.20, -0.4, 0.4, 1200);
addUiClick(35.3, 0.22, 1650, 0.0); // Click Here -> Cloud!
addWaveWhoosh(35.8, 0.9, 0.22, 0.0, 0.0, 1450); // Launches to cloud!
addWaveWhoosh(38.0, 0.75, 0.20, 0.5, -0.5, 1000); // Sweeps down to Phones
addUiClick(40.2, 0.24, 1550, 0.25); // Tap Allow on Phone!
addChime(40.35, [69, 76, 81], 0.14, 0.03); // Approved!
addUiClick(42.2, 0.20, 1750, 0.25); // Commit & Push!

// Scene 6: Git, Terminal, Mods & AI Themes (44 - 52s, f=2640..3120)
addWaveWhoosh(44.0, 0.65, 0.19, -0.5, 0.5, 1100);
addUiClick(45.5, 0.15, 1500, 0.1); // AI commit message spark
addWaveWhoosh(48.0, 1.0, 0.25, -0.8, 0.8, 1500); // Theme Wave Sweep!
addChime(48.2, [65, 72, 76, 79], 0.12, 0.04); // Theme shift 1
addChime(49.2, [67, 74, 77, 81], 0.12, 0.04); // Theme shift 2
addUiClick(50.3, 0.20, 1700, 0.0); // Mod button spawns live!

// Scene 7: Better Together + Finale (52 - 60s, f=3120..3600)
addWaveWhoosh(52.0, 0.85, 0.20, -0.5, 0.5, 950);
addChime(52.4, [62, 69, 74, 77], 0.12, 0.05); // Abdoh + Codoh bridge
addWaveWhoosh(54.8, 1.1, 0.24, -0.6, 0.6, 1250); // Wave draws back into { ~ }
addSubDrop(55.5, 0.48); // Grand finale lockup!
addChime(55.5, [53, 60, 64, 67, 69, 72, 76, 81], 0.15, 0.045); // Resonant Fmaj9 finale

// =========================================================================
// STEREO DIFFUSE REVERB (4-comb + 2-allpass Schroeder network)
// =========================================================================
const combDelaysL = [1557, 1617, 1491, 1422];
const combDelaysR = [1580, 1640, 1514, 1445];
const combGains = [0.76, 0.74, 0.73, 0.72];

function applyReverb(src, delays) {
  const out = new Float64Array(TOTAL_SAMPLES);
  for (let c = 0; c < delays.length; c++) {
    const d = delays[c];
    const g = combGains[c];
    const buf = new Float64Array(d);
    let idx = 0;
    let damp = 0;
    for (let i = 0; i < TOTAL_SAMPLES; i++) {
      const y = buf[idx];
      damp = y * 0.72 + damp * 0.28; // warm dark reverb tail
      buf[idx] = src[i] + damp * g;
      out[i] += y * 0.26;
      idx++;
      if (idx === d) idx = 0;
    }
  }
  return out;
}

const wetL = applyReverb(REV_L, combDelaysL);
const wetR = applyReverb(REV_R, combDelaysR);

// Master mix, soft warm saturation, smooth end fade, and -1.0 dBFS peak normalize
let peak = 0;
const masterL = new Float64Array(TOTAL_SAMPLES);
const masterR = new Float64Array(TOTAL_SAMPLES);
for (let i = 0; i < TOTAL_SAMPLES; i++) {
  const t = i / SR;
  const fadeIn = Math.min(1, t / 0.12);
  const fadeOut = t > 58.2 ? Math.max(0, (DURATION - t) / 1.8) ** 1.5 : 1;
  const env = fadeIn * fadeOut;
  const sl = Math.tanh((L[i] + wetL[i] * 0.55) * 1.05) * env;
  const sr = Math.tanh((R[i] + wetR[i] * 0.55) * 1.05) * env;
  masterL[i] = sl;
  masterR[i] = sr;
  const p = Math.max(Math.abs(sl), Math.abs(sr));
  if (p > peak) peak = p;
}

const normGain = peak > 0 ? 0.89 / peak : 1.0;

// Write 16-bit PCM WAV
const wavPath = path.join(OUT_DIR, "soundtrack.wav");
const mp3Path = path.join(OUT_DIR, "soundtrack.mp3");
const dataBytes = TOTAL_SAMPLES * 4;
const buf = Buffer.alloc(44 + dataBytes);
buf.write("RIFF", 0);
buf.writeUInt32LE(36 + dataBytes, 4);
buf.write("WAVE", 8);
buf.write("fmt ", 12);
buf.writeUInt32LE(16, 16);
buf.writeUInt16LE(1, 20); // PCM
buf.writeUInt16LE(2, 22); // stereo
buf.writeUInt32LE(SR, 24);
buf.writeUInt32LE(SR * 4, 28);
buf.writeUInt16LE(4, 32);
buf.writeUInt16LE(16, 34);
buf.write("data", 36);
buf.writeUInt32LE(dataBytes, 40);

let offset = 44;
for (let i = 0; i < TOTAL_SAMPLES; i++) {
  const vl = Math.max(-1, Math.min(1, masterL[i] * normGain));
  const vr = Math.max(-1, Math.min(1, masterR[i] * normGain));
  buf.writeInt16LE(Math.round(vl * 32767), offset);
  buf.writeInt16LE(Math.round(vr * 32767), offset + 2);
  offset += 4;
}

fs.writeFileSync(wavPath, buf);
execFileSync("ffmpeg", [
  "-y",
  "-i",
  wavPath,
  "-codec:a",
  "libmp3lame",
  "-b:a",
  "256k",
  mp3Path,
], { stdio: "ignore" });
fs.unlinkSync(wavPath);
console.log(`Generated ${mp3Path} (${DURATION}s, ${SR}Hz stereo, peak=${peak.toFixed(3)})`);
