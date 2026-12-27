# The Abdoh update video

88 seconds, 1920×1080, 60 fps. Everything is made in code: the picture with Remotion and three.js,
the music and sounds with numpy.

- `src/timeline.ts`: what is said and when, and the scenes. `src/scenes/`: one file per scene.
  `src/overlay/Overlay.tsx`: captions and titles.
- `audio/voices.py <models>`: the voices (Abdoh speaks with its own default Piper voice).
  `audio/envelope.py`: how loud they are, for the moving string. `audio/score.py`: music, sounds and mix.
- `capture/`: takes the pictures of the real app from its demo pages.
- `public/moneo-512.png`: Moneo's own icon, from its repository.

```
npm install
python audio/score.py             # public/film.wav (needs numpy scipy soundfile numba pedalboard)
npx remotion studio src/index.tsx # look at it live
node render.mjs                   # the picture, scene by scene (add "24 28" to redo only 24-28 s)
node render.mjs mux               # joins it with the sound: ../abdoh-update.mp4
```
