The two apps' own typefaces, from Fontsource (variable fonts, as `.woff2`). Kept here so
that both look the same on every computer and phone, without asking a server for them.

- **Readex Pro** (Abdoh): one design for Latin and Arabic letters, made to be easy to read.
  SIL Open Font License 1.1, see `OFL-readex-pro.txt`.
- **Recursive** (Codoh): one family that goes from a text face to a code face, so words and code
  belong together. Its variable font cut in two with fontTools (`recursive-*`: `MONO` 0,
  `recursive-mono-*`: `MONO` 1; weights 300 to 800, upright), a third of the size. SIL Open Font License 1.1, see `OFL-recursive.txt`.

A browser only loads the files whose letters are on the page (`unicode-range` in each `app.css`).
