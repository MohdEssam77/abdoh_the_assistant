"""Abdoh's looks: web/looks.js turns the page's own colours, abdoh/looks.py names them."""

import json
import re
import shutil
import subprocess

import pytest

from abdoh import looks
from abdoh.phone.server import WEB_DIR as PHONE_WEB
from abdoh.self_layout import SelfLayout
from abdoh.ui.app import WEB_DIR
from abdoh_core.layout import LayoutStore
from abdoh_core.web import SHARED_WEB_DIR

SRC = SHARED_WEB_DIR / "looks.js"
node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
OWN = ["#3a6cf0", "#ffee00", "#ff0000", "#777777", "#7a00ff", "#00ff88", "#000000", "#ffffff"]
READ = [("--text", "--bg"), ("--text", "--panel-2"), ("--muted", "--panel"),
        ("--accent-text", "--panel"), ("--on-accent", "--accent"), ("--voice-text", "--panel"),
        ("--you-text", "--you"), ("--side-text", "--frame"),
        ("--side-muted", "--frame")]  # fmt: skip


def run(script: str):
    code = f"const L = require({json.dumps(str(SRC))});\n" + script
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def colours(css: str) -> dict[str, dict[str, str]]:
    """The page's own colours, in light and in dark."""
    light, dark = css.index("\n:root {"), css.index('\n:root[data-theme="dark"] {')
    found = [
        dict(re.findall(r"(--[\w-]+): ([^;]+);", css[at : css.index("\n}", at)]))
        for at in (light, dark)
    ]
    return {"light": found[0], "dark": {**found[0], **found[1]}}


def turned(css_file) -> dict:
    pages = colours(css_file.read_text(encoding="utf-8"))
    return run(
        f"const pages = {json.dumps(pages)}, own = {json.dumps(OWN)}, out = {{}};\n"
        "for (const [mode, page] of Object.entries(pages)) {\n"
        "  for (const id of [...Object.keys(L.LOOKS), ...own]) {\n"
        "    const look = id[0] === '#' ? L.own(id) : L.LOOKS[id];\n"
        "    out[`${mode} ${id}`] = { ...page, ...L.turned(page, look) };\n"
        "  }\n"
        "}\n"
        "console.log(JSON.stringify(out));"
    )


def luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@node
@pytest.mark.parametrize("page", [WEB_DIR / "app.css", PHONE_WEB / "phone.css"])
def test_text_is_easy_to_read_in_every_look_and_any_colour_of_yours(page):
    for name, look in turned(page).items():
        for text, back in READ:
            assert contrast(look[text], look[back]) >= 4.5, (name, text, back)


@node
def test_the_app_knows_the_pages_looks_and_their_frames():
    known = run(
        "console.log(JSON.stringify([L.LOOKS, L.CORNERS, L.TEXT].map((t) => "
        "Object.entries(t).map(([id, v]) => [id, v.name || v[0]]))))"
    )
    names = [[id_, look[0]] for id_, look in looks.LOOKS.items()]
    assert known == [names, [list(c) for c in looks.CORNERS], [list(t) for t in looks.TEXT]]
    for page in (WEB_DIR / "app.css", PHONE_WEB / "phone.css"):
        for at, look in turned(page).items():
            mode, id_ = at.split()
            if id_ in looks.LOOKS:
                assert looks.frame_colour(mode, id_) == look["--frame"], (at, page.name)


@node
def test_abdohs_own_look_changes_nothing():
    own = {"--bg": "#f5faf7"}
    assert run(f"console.log(JSON.stringify(L.turned({json.dumps(own)}, L.LOOKS.abdoh)))") == own


def test_the_look_by_voice(tmp_path):
    mine = SelfLayout(tmp_path)

    def now():
        return LayoutStore.of(tmp_path).place("look").get("options", {})

    assert mine.do("colours | look | ocean") == (True, "") and now() == {"colours": "ocean"}
    assert mine.do("colours | the look | #FF8800") == (True, "")
    assert now() == {"colours": "own", "own": "#ff8800"} == looks.worn(tmp_path)
    assert mine.do("text | look | up") == (True, "") and now()["text"] == "large"
    assert mine.do("text | look | larger") == (True, "")
    assert mine.do("text | look | up") == (False, "That's as far as it goes: Larger.")
    assert mine.do("corners | look | down") == (True, "") and now()["corners"] == "square"
    assert mine.do("corners | look | down") == (False, "That's as far as it goes: Square.")
    assert mine.do("colours | look | plaid")[0] is False
    assert mine.do("undo") == (True, "") and "corners" not in now()
    assert mine.do("reset | look") == (True, "") and looks.worn(tmp_path) == {}
