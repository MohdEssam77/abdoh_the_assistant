"""Look for "null", "undefined" or "NaN" on every page of the window, and every view of the phone.

Renders each page with the made-up demo data (index.html?demo) and with an empty install
(?demo=empty: nothing made yet, values Python sends as null), in headless Microsoft Edge, and
prints any page whose text has one of those words. No Abdoh, microphone or account needed.
Usage: python scripts/check_pages.py   (exits 1 when it found one)
"""

import html
import re
import subprocess
import sys
import tempfile

from take_screenshots import PAGE, PHONE, find_edge

PAGES = ["home", "codoh", "modes", "lamps", "roles", "roles&picture", "memory", "commands",
         "permissions", "settings", "catalog"]  # fmt: skip
PHONE_VIEWS = ["", "open=codoh", "open=codoh&chat=c1", "show=screen", "open=settings",
               "open=controls"]  # fmt: skip
BAD = re.compile(r"\b(null|undefined|NaN|None)\b")


def text_of(dom: str) -> str:
    """The page's visible words: no scripts, styles or tags."""
    dom = re.sub(r"<(script|style|svg)\b.*?</\1>", " ", dom, flags=re.S | re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", dom))


def dump(edge: str, profile: str, url: str) -> str:
    done = subprocess.run(
        [edge, "--headless=new", "--disable-gpu", "--no-first-run",
         "--allow-file-access-from-files", f"--user-data-dir={profile}",
         "--virtual-time-budget=6000", "--dump-dom", url],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )  # fmt: skip
    return done.stdout


def main() -> int:
    edge = find_edge()
    if edge is None:
        print("Microsoft Edge (or Chrome) wasn't found.")
        return 1
    kinds = ("", "=empty")
    urls = [f"{PAGE.as_uri()}?demo{kind}&page={page}" for kind in kinds for page in PAGES]
    urls += [f"{PHONE.as_uri()}?demo{kind}&{view}" for kind in kinds for view in PHONE_VIEWS]
    found = 0
    with tempfile.TemporaryDirectory() as profile:
        for url in urls:
            words = text_of(dump(edge, profile, url))
            for match in BAD.finditer(words):
                around = " ".join(words[max(0, match.start() - 60) : match.end() + 60].split())
                print(f"{url.split('/')[-1]}: ...{around}...")
                found += 1
    print(f"{found} found on {len(urls)} pages." if found else f"None on {len(urls)} pages.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
