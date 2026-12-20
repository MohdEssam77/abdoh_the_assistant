"""Draw the standalone Codoh phone PWA home-screen icons (src/codoh/phone/web/icon-*.png)
from Codoh's logo (codoh.logo). Full squares so iOS/Android mask and round the corners cleanly.

    python scripts/make_codoh_icons.py
"""

from pathlib import Path

from codoh.logo import tile

WEB = Path(__file__).resolve().parents[1] / "src" / "codoh" / "phone" / "web"
SIZES = {"icon-180.png": 180, "icon-192.png": 192, "icon-512.png": 512}


def generate(target: Path = WEB) -> list[Path]:
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, size in SIZES.items():
        out = target / name
        tile(size, rounded=False, glyph=0.56).convert("RGB").save(out, optimize=True)
        written.append(out)
    return written


if __name__ == "__main__":
    for path in generate():
        print("wrote", path)
