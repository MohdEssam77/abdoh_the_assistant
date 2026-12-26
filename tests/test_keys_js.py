"""keys.js: the one table of keyboard shortcuts both windows use."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")


def run(script: str):
    start = 'const read = require("fs").readFileSync(process.argv[1], "utf8");'
    start += 'const Keys = (0, eval)(read + "; Keys");'
    done = subprocess.run(
        ["node", "-e", start + script, str(SHARED_WEB_DIR / "keys.js")],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_what_was_pressed_is_the_same_on_every_keyboard():
    pressed = run("""
const k = (key, code, mods = "") => Keys.pressed({ key, code, ctrlKey: mods.includes("c"),
  altKey: mods.includes("a"), shiftKey: mods.includes("s") });
console.log(JSON.stringify({
  plain: k("K", "KeyK", "cs"), german_z: k("z", "KeyY", "c"), arabic: k("\\u0645", "KeyL", "c"),
  german_tick: k("Dead", "Backquote", "c"),
  slash: k("/", "Digit7", "cs"), plus: k("+", "Equal", "cs"),
  pad: k("+", "NumpadAdd", "c"),
  escape: k("Escape", "Escape"), only: k("Control", "ControlLeft", "c"),
  altgr: k("@", "KeyQ", "ca"), f3: k("F3", "F3", "s"),
}));""")
    assert pressed["plain"] == ["ctrl+shift+k"]
    assert pressed["german_z"] == ["ctrl+z"]
    assert "ctrl+l" in pressed["arabic"]
    assert pressed["german_tick"] == ["ctrl+`"]
    assert pressed["slash"] == ["ctrl+/", "ctrl+shift+7"]
    assert "ctrl++" in pressed["plus"] and pressed["pad"] == ["ctrl++"]
    assert pressed["escape"] == ["esc"] and pressed["only"] == []
    assert "ctrl+alt+q" in pressed["altgr"] and pressed["f3"] == ["shift+f3"]


def test_the_first_that_means_something_now_runs():
    said = run("""
const done = []; let on = false, stopped = 0;
Keys.add({ id: "a", keys: "ctrl+k", when: () => on, run: () => { done.push("a"); } },
  { id: "b", keys: ["ctrl+k", "f5"], run: () => { done.push("b"); } },
  { id: "c", keys: "ctrl+l", run: () => false },
  { id: "d", keys: "esc", soft: true, run: () => { done.push("d"); } });
const press = (key, code, ctrlKey = false, more = {}) =>
  Keys.onKey({ key, code, ctrlKey, preventDefault() { stopped += 1; }, ...more });
press("k", "KeyK", true); on = true; press("k", "KeyK", true); press("F5", "F5");
const before = stopped; press("l", "KeyL", true); press("Escape", "Escape");
press("k", "KeyK", true, { isComposing: true });
console.log(JSON.stringify({ done, before, after: stopped }));""")
    assert said == {"done": ["b", "a", "b", "d"], "before": 3, "after": 3}


def test_keys_are_written_as_on_the_keyboard():
    said = run("""console.log(JSON.stringify(["ctrl+shift+e", "ctrl++", "ctrl+-", "shift+f3",
      "alt+up"].map(Keys.words)));""")
    assert said == ["Ctrl+Shift+E", "Ctrl++", "Ctrl+−", "Shift+F3", "Alt+↑"]
