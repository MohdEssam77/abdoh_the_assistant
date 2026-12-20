"""Refresh the app screenshots on the two download pages (docs/*.png and docs/codoh/*.png).

Renders Abdoh's and Codoh's pages with made-up demo data (?demo) in Microsoft Edge without a
window, in light and dark, and their phone apps (phones side by side, on a transparent background).
No Abdoh, Codoh, microphone or account needed.
Usage: python scripts/take_screenshots.py [abdoh|codoh]   (both without a name)
"""

import contextlib
import shutil
import sys
import tempfile
from base64 import b64encode
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DOCS = ROOT / "docs"
SHARED = SRC / "abdoh_core" / "web"
# The four pages, as the apps serve them: their own folder first, then the shared one.
WEB = {
    "abdoh": SRC / "abdoh" / "ui" / "web",
    "abdoh_phone": SRC / "abdoh" / "phone" / "web",
    "codoh": SRC / "codoh" / "ui" / "web",
    "codoh_phone": SRC / "codoh" / "phone" / "web",
}
# Where each app's shots go, its window's size, and <name>-<theme>.png -> the page's settings
SHOTS = {
    "abdoh": (DOCS, (1100, 690), {
        "app": "page=home",
        "modes": "page=modes",
        "roles": "page=roles&role=Math%20teacher",  # a lesson: code, a formula, a word list
        "memory": "page=memory",
    }),
    "codoh": (DOCS / "codoh", (1280, 803), {
        "app": "chat=demo-1",  # a finished chat: the steps, the edit, the tests
        "steps": "chat=demo-4&steps=done",  # one task, three models
    }),
}  # fmt: skip
# phone-<theme>.png: what each phone shows
PHONES = {
    "abdoh": [
        "demo",  # the conversation
        "demo&show=controls",  # the everyday controls
        "demo&show=screen",  # the computer's screen, with control on
    ],
    "codoh": [
        "demo",  # the projects and their chats
        "demo&chat=c1",  # Codoh asking before it runs the tests
    ],
}
# Run in a page: done when its words haven't changed for 0.6 s (the demos fill in step by step),
# or after 8 s (a demo that keeps counting).
SETTLED = """async () => {
  const end = Date.now() + 8000;
  let seen = "", since = Date.now();
  while (Date.now() < end && Date.now() - since < 600) {
    const now = document.body.innerText;
    const opening = document.documentElement.dataset.opening;
    if (now !== seen || opening) { seen = now; since = Date.now(); }
    await new Promise((r) => setTimeout(r, 50));
  }
}"""
EDGE = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


def find_edge() -> str | None:
    found = next((str(p) for p in EDGE if p.is_file()), None)
    return found or shutil.which("msedge") or shutil.which("chromium") or shutil.which("chrome")


@contextlib.contextmanager
def serve_pages():
    """Serve the four pages on localhost, the way the windows do: {name: address}."""
    sys.path.insert(0, str(SRC))
    from abdoh_core.webview_util import LocalAssetServer

    with contextlib.ExitStack() as stack:
        yield {
            name: stack.enter_context(LocalAssetServer(folder, SHARED)).url("index.html")
            for name, folder in WEB.items()
        }


def shoot(browser, url: str, size: tuple[int, int], theme: str, transparent=False) -> bytes:
    """A picture (PNG) of the page, once it has settled."""
    page = browser.new_page(
        viewport={"width": size[0], "height": size[1]},
        device_scale_factor=2,
        color_scheme=theme,
        reduced_motion="reduce",  # no fade-in: the shot would catch the messages half-visible
    )
    page.goto(url, wait_until="networkidle")
    page.evaluate(SETTLED)
    picture = page.screenshot(omit_background=transparent)
    page.close()
    return picture


def phones_page(pictures: list[bytes]) -> str:
    """Phone frames side by side, each around a picture of the phone page."""
    frames = "".join(
        f'<div class="phone"><img src="data:image/png;base64,{b64encode(picture).decode()}"></div>'
        for picture in pictures
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; background: transparent; }}
body {{ display: flex; gap: 56px; padding: 40px 50px 60px; }}
.phone {{ width: 390px; height: 844px; padding: 12px; border-radius: 58px; background: #050608;
  box-shadow: 0 0 0 2px #2c313b, 0 30px 60px -24px rgba(0, 0, 0, 0.55); }}
img {{ width: 390px; height: 844px; border-radius: 46px; display: block; }}
</style></head><body>{frames}</body></html>"""


def save(out: Path, picture: bytes) -> None:
    out.write_bytes(picture)
    print(f"Saved {out}")


def main(argv: list[str] | None = None) -> int:
    apps = (sys.argv[1:] if argv is None else argv) or list(SHOTS)
    if unknown := [name for name in apps if name not in SHOTS]:
        print(f"Unknown: {', '.join(unknown)}. Use abdoh or codoh.")
        return 1
    edge = find_edge()
    if edge is None:
        print("Microsoft Edge (or Chrome) wasn't found.")
        return 1
    with serve_pages() as at, sync_playwright() as p, tempfile.TemporaryDirectory() as spare:
        browser = p.chromium.launch(executable_path=edge)
        for app in apps:
            folder, size, shots = SHOTS[app]
            folder.mkdir(exist_ok=True)
            phones = PHONES[app]
            wide = 100 + 414 * len(phones) + 56 * (len(phones) - 1)
            for theme in ("light", "dark"):
                for name, query in shots.items():
                    url = f"{at[app]}?demo&{query}&theme={theme}"
                    save(folder / f"{name}-{theme}.png", shoot(browser, url, size, theme))
                phone = at[f"{app}_phone"]
                page = Path(spare) / "phones.html"
                page.write_text(
                    phones_page(
                        [shoot(browser, f"{phone}?{query}&theme={theme}", (390, 844), theme)
                         for query in phones]
                    ),
                    encoding="utf-8",
                )  # fmt: skip
                picture = shoot(browser, page.as_uri(), (wide, 944), theme, transparent=True)
                save(folder / f"phone-{theme}.png", picture)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
