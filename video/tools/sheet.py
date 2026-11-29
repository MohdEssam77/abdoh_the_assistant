"""Tile stills into one contact sheet: python tools/sheet.py out.png a.png b.png ... (3 across)."""

import sys

from PIL import Image, ImageDraw

out, files = sys.argv[1], sys.argv[2:]
w, h = 640, 360
cols = 3
rows = (len(files) + cols - 1) // cols
sheet = Image.new("RGB", (cols * w, rows * (h + 22)), "#333")
d = ImageDraw.Draw(sheet)
for i, f in enumerate(files):
    im = Image.open(f).convert("RGB").resize((w, h))
    x, y = (i % cols) * w, (i // cols) * (h + 22)
    sheet.paste(im, (x, y + 22))
    d.text((x + 4, y + 4), f.split("/")[-1], fill="#fff")
sheet.save(out)
