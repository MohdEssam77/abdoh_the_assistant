"""Refresh the app screenshots on the download page (docs/*.png).

Renders the app's page with made-up demo data (index.html?demo) in headless Microsoft Edge, in
light and dark, and the phone page (three phones side by side, on a transparent background).
No Abdoh, microphone or account needed. Usage: python scripts/take_screenshots.py
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "src" / "abdoh" / "ui" / "web" / "index.html"
PHONE = ROOT / "src" / "abdoh" / "phone" / "web" / "index.html"
# docs/<name>-<theme>.png -> the app's page (and the demo's other settings)
SHOTS = {
    "app": "page=home",
    "modes": "page=modes",
    "roles": "page=roles&role=Math%20teacher",  # a lesson: code, a formula, a word list
    "memory": "page=memory",
    "codoh": "page=codoh&chat=demo-1",  # a finished chat: the steps, the edit, the tests
}
# docs/phone-<theme>.png: the phone page three times -> what each phone shows
PHONES = [
    "demo",  # the conversation
    "demo&open=codoh&chat=c1",  # Codoh asking before it runs the tests
    "demo&show=screen",  # the computer's screen, with control on
]
EDGE = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


def find_edge() -> str | None:
    found = next((str(p) for p in EDGE if p.is_file()), None)
    return found or shutil.which("msedge") or shutil.which("chromium") or shutil.which("chrome")


def phones_page(theme: str) -> str:
    """Three phone frames, each showing the phone page in its own state."""
    frames = "".join(
        f'<div class="phone"><iframe src="{PHONE.as_uri()}?{query}&theme={theme}"></iframe></div>'
        for query in PHONES
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; background: transparent; }}
body {{ display: flex; gap: 56px; padding: 40px 50px 60px; }}
.phone {{ width: 390px; height: 844px; padding: 12px; border-radius: 58px; background: #050608;
  box-shadow: 0 0 0 2px #2c313b, 0 30px 60px -24px rgba(0, 0, 0, 0.55); }}
iframe {{ width: 390px; height: 844px; border: 0; border-radius: 46px; display: block; }}
</style></head><body>{frames}</body></html>"""


def shoot(
    edge: str, profile: str, url: str, out: Path, size: str, transparent=False, wait=8000
) -> None:
    subprocess.run(
        [edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
         # no fade-in animations: the shot would catch the messages half-visible
         "--force-prefers-reduced-motion", "--allow-file-access-from-files",
         *(["--default-background-color=00000000"] if transparent else []),
         f"--user-data-dir={profile}", "--force-device-scale-factor=2",
         f"--window-size={size}", f"--virtual-time-budget={wait}",
         f"--screenshot={out}", url],
        check=True, capture_output=True,
    )  # fmt: skip
    print(f"Saved {out}")


def main() -> int:
    edge = find_edge()
    if edge is None:
        print("Microsoft Edge (or Chrome) wasn't found.")
        return 1
    with tempfile.TemporaryDirectory() as profile:
        for name, query in SHOTS.items():
            for theme in ("light", "dark"):
                out = ROOT / "docs" / f"{name}-{theme}.png"
                shoot(edge, profile, f"{PAGE.as_uri()}?demo&{query}&theme={theme}", out, "1100,690")
        for theme in ("light", "dark"):
            page = Path(profile) / f"phones-{theme}.html"
            page.write_text(phones_page(theme), encoding="utf-8")
            out = ROOT / "docs" / f"phone-{theme}.png"
            # the phones open their screens one after another: give them time to settle
            shoot(edge, profile, page.as_uri(), out, "1494,944", transparent=True, wait=20000)
    return 0


if __name__ == "__main__":
    sys.exit(main())
