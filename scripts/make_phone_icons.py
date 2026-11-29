"""Draw the phone page's home-screen icons (src/abdoh/phone/web/icon-*.png) from Abdoh's logo
(abdoh.logo). Full squares: the phone rounds the corners itself, and the A stays inside the middle
60% (safe for Android's round "maskable" icons).

    python scripts/make_phone_icons.py
"""

from pathlib import Path

from abdoh.logo import tile

WEB = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "phone" / "web"
SIZES = {"icon-180.png": 180, "icon-192.png": 192, "icon-512.png": 512}

if __name__ == "__main__":
    WEB.mkdir(parents=True, exist_ok=True)
    for name, size in SIZES.items():
        tile(size, rounded=False, glyph=0.56).convert("RGB").save(WEB / name, optimize=True)
        print("wrote", WEB / name)
