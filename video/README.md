# Abdoh's launch videos

Two videos made with [Remotion](https://www.remotion.dev), neither part of the app:

- **Trailer** (80 s, `out/abdoh-trailer.mp4`): the loud one. "Your PC has never heard a word you
  said. Until now." A waveform hears "Hey Abdoh" and curls into a ring of 16,000 particles, the
  particles become the logo, then a chapter per feature on a 120 BPM score: just say it, movie
  mode, everyday things, watching your screen, Codoh, Act as, talking over it (the music
  tape-stops on "Wait."), memory, the phone, the numbers, a tunnel of everything else, and the
  logo again.
- **Launch** (60 s, `out/abdoh-launch.mp4`): the calm tour, described below.

## The trailer

Needs the footage from `tools/rec.py` (below) first.

```
..\.venv\Scripts\python tools\trailer_voices.py   # its lines -> public/audio/trailer, src/trailer_voices.json
..\.venv\Scripts\python tools\trailer_music.py    # score + voices, mixed -> public/audio/trailer/mix.wav
npm run render:trailer                              # -> out/abdoh-trailer.mp4
node tools/stills.mjs --id Trailer 8.4 38.9         # single frames; sh tools/sheets.sh makes contact sheets
```

`src/trailer.json` holds every scene, mark and spoken line; the picture (`src/trailer/`), the
score and the mix all read it. The particles (`src/trailer/Particles.tsx`) move entirely in a
vertex shader, so each frame depends only on its time. The audio is mixed in Python (the music
ducks under voices, Abdoh's voice gets a little room), so the video plays one finished track.

## The launch tour

A 60-second video made with [Remotion](https://www.remotion.dev): a 3D office (someone comes
home, "Hey Abdoh, I'm back", the lamps come on, "work mode", the monitors start), then a tour of
the app recorded from its real pages, then the logo. Not part of the app.

## Make it

Needs Node 22, ffmpeg, Microsoft Edge and the repo's Python environment (`..\.venv`).

```
npm install
..\.venv\Scripts\python tools\voices.py        # the spoken lines (downloads Kokoro once, 325 MB)
..\.venv\Scripts\python tools\rec.py screen_editor screen_music home watch board codoh memory lamps phone_call phone_screen phone_codoh
..\.venv\Scripts\python tools\music.py         # the soundtrack, ducked under the voices
npm run render                                  # -> out/abdoh-launch.mp4
```

`npm run studio` opens Remotion's preview to scrub through it; `node tools/stills.mjs 7.5 13.6`
renders single frames.

## How it fits together

- `src/timeline.json`: every scene's start and end and every spoken line. The video, the
  soundtrack and the subtitles all read it, so change times there.
- `tools/rec.py` records "footage" of the app's own pages (their `?demo` mode, made-up data) in
  headless Edge, frame by frame. Each shot is a small script in `tools/shots/` that puts the page
  in its state at time `t` (messages arriving, the board filling, Codoh working).
- `src/Office3D.tsx` is the office (three.js through `@remotion/three`); `src/Launch.tsx` lays
  out the scenes; `src/ui.tsx` has the captions, subtitles, window and phone frames.
- `tools/voices.py` speaks the lines with Abdoh's own speech code: the person is Kokoro's
  "Michael", Abdoh is its usual Piper "Ryan".

Remotion is free for individuals and companies of up to 3 people; bigger companies need a
company license.
