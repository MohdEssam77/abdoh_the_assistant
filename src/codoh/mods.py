"""Changing Codoh by asking (ABDOH_EPIC_25.md, stories 325 and 326): the user's mods.

A mod is a folder `<app_dir>/mods/<id>/` with `mod.json` (`name`, `about`, `on`, `made`) and
`mod.css` and/or `mod.js`. The page loads the mods that are on, last (`mods.js` on the page,
`window.CodohMods`); a mod that breaks is turned off. Mods change what the user sees and touches
(hide, rename, move, add a menu item or button that does something Codoh already does, the
look); they never change how Codoh works inside: that's compiled into the app, and would break
with every update.

Settings > Customize starts a normal Codoh chat in the `mods/` folder (a git repository, so a
reply's changes can be undone), with a brief: the API, the rules, and a read-only copy of
Codoh's page files to look at (`mods/.reference/`, refreshed for each version, kept out of git).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from abdoh_core.files import read_text, write_atomic
from abdoh_core.proc import NO_WINDOW
from codoh import self_layout
from codoh.engine import policy

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent / "ui" / "web"  # Codoh's page (codoh/ui/app.py)
FOLDER = "mods"
REFERENCE = ".reference"
PAGE_FILES = ("index.html", "codoh.js", "settings.js", "shell.js", "call.js", "machines.js",
              "customize.js", "beside.js", "save.js", "codoh.css", "app.css",
              "features.json")  # fmt: skip
SHARED_FILES = ("themes.js", "markdown.js")
# Page calls a mod may make (`CodohMods.call`): they read, or do what the user could click.
CALLS = ("codoh_state", "codoh_chat", "codoh_folder", "codoh_git_stamp", "codoh_send",
         "codoh_new_chat", "open_link", "codoh_open_folder")  # fmt: skip

CANT = (
    "Mods change Codoh's pages: what you see and touch. Changing how Codoh works inside (how it "
    "runs the agents, what it sends them, its settings) would mean changing its Python, which is "
    "compiled into Codoh.exe and replaced by every update, and could leave Codoh unable to "
    "start. So that can't be done with a mod."
)

README = """# Codoh mods

Each folder here is a mod: `mod.json` (`{"name": "...", "about": "...", "on": true}`) and
`mod.css` and/or `mod.js`. Codoh loads the mods that are on, after its own page, every time the
page opens. A mod that throws is turned off, with a note. Hold Shift while Codoh opens (or use
the tray's "Open without mods") to start without any.

`mod.js` runs as `function (CodohMods) { ... }`. What it can use:

- `CodohMods.hide(feature)`: hide something, for good.
- `CodohMods.rename(feature, text)`: change its label.
- `CodohMods.move(feature, {before: other} | {after: other})`
- `CodohMods.addMenuItem(menu, {label, line, icon, run})`: a menu item; `menu` is a menu's
  name (`chat`, `app`, `box`, `file`, `commit`, `branch`, `model`, `mode`, `effort`, `where`).
- `CodohMods.addButton(place, {label, icon, title, run})`: a button; `place` is `top` (the
  chat's top bar) or `box` (next to the message box's tools).
- `CodohMods.on(event, fn)`: `chat-opened` ({id}), `reply-done` ({id}).
- `CodohMods.chat()`: the open chat's id. `CodohMods.toast(text)`.
- `CodohMods.call(name, ...args)`: only these page calls: {calls}.

A `feature` is a name from `features.json` (`item.fork` is the menu item "Fork", `box.effort`
the effort pill, `#cx-send` the send button: any `#id` or `[data-feature=...]` on the page).
`.reference/` holds a copy of Codoh's page files to look at: never edit it, it's replaced.
"""

BRIEF = """You're changing how Codoh (this coding app) looks and works for its user, with a \
mod. Work only in this folder (`mods/`): make or change `mods/<a short id>/mod.json` \
(name, about, "on": true) and its `mod.css` and/or `mod.js`. Read README.md for what a mod \
can use, `.reference/features.json` for the names of Codoh's buttons, menus and panels, and \
`.reference/` for Codoh's page files (read them to find what to change; never edit them). \
Only use the `CodohMods.call` names README.md lists. Keep each change small, and say in one \
or two sentences what you changed. Codoh reloads its page after your reply, so the user sees \
it at once, and can undo it.
{cant}

What the user wants: {words}"""


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:40] or "mod"


class Mods:
    def __init__(self, app_dir: Path):
        self.folder = Path(app_dir) / FOLDER
        self.why_not = policy.mods_why_not(app_dir)  # a rule against them: none is on

    # ----- the list -----

    def _info(self, path: Path) -> dict | None:
        try:
            data = json.loads(read_text(path / "mod.json"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        css, js = (path / "mod.css").is_file(), (path / "mod.js").is_file()
        if not css and not js:
            return None
        on = data.get("on", True) is not False and not self.why_not
        stamp = 0
        try:
            with os.scandir(path) as files:
                for f in files:
                    if f.is_file():  # its time comes with the list: it may be gone by now
                        stamp = max(stamp, f.stat().st_mtime_ns)
        except OSError:
            pass
        return {"id": path.name, "name": str(data.get("name") or path.name),
                "about": str(data.get("about") or ""), "on": on,
                "css": css, "js": js, "made": data.get("made") or "",
                "stamp": str(stamp)}  # fmt: skip

    def all(self) -> list[dict]:
        if not self.folder.is_dir():
            return []
        found = []
        for path in sorted(self.folder.iterdir()):
            if path.is_dir() and not path.name.startswith("."):
                info = self._info(path)
                if info is not None:
                    found.append(info)
        return found

    def _write(self, mod_id: str, change: dict) -> bool:
        path = self._path(mod_id)
        if path is None:
            return False
        try:
            data = json.loads(read_text(path / "mod.json"))
            data.update(change)
            write_atomic(path / "mod.json", json.dumps(data, indent=2, ensure_ascii=False))
            return True
        except (OSError, ValueError):
            log.warning("Couldn't change the mod %s", mod_id, exc_info=True)
            return False

    def _path(self, mod_id: str) -> Path | None:
        name = str(mod_id or "")
        if not re.fullmatch(r"[\w.-]+", name) or name.startswith("."):
            return None
        path = self.folder / name
        return path if (path / "mod.json").is_file() else None

    def set_on(self, mod_id: str, on: bool) -> bool:
        return not (on and self.why_not) and self._write(mod_id, {"on": bool(on)})

    def rename(self, mod_id: str, name: str) -> bool:
        name = " ".join(str(name or "").split())[:60]
        return bool(name) and self._write(mod_id, {"name": name})

    def delete(self, mod_id: str) -> bool:
        path = self._path(mod_id)
        if path is None:
            return False
        shutil.rmtree(path, ignore_errors=True)
        return not path.exists()

    def all_off(self) -> int:
        n = 0
        for mod in self.all():
            if mod["on"] and self.set_on(mod["id"], False):
                n += 1
        return n

    # ----- asking an AI to change Codoh -----

    def prepare(self, version: str, web_dir: Path, shared_dir: Path) -> Path:
        """The folder, ready for a Customize chat: README.md, a git repository, and a fresh
        `.reference/` copy of the page files for this version."""
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "README.md").write_text(README.replace("{calls}", ", ".join(CALLS)), "utf-8")
        (self.folder / ".gitignore").write_text(f"{REFERENCE}/\n", "utf-8")
        reference = self.folder / REFERENCE
        mark = reference / "VERSION"
        if not mark.is_file() or mark.read_text("utf-8").strip() != version:
            shutil.rmtree(reference, ignore_errors=True)
            reference.mkdir(parents=True, exist_ok=True)
            for name in PAGE_FILES:
                if (Path(web_dir) / name).is_file():
                    shutil.copy2(Path(web_dir) / name, reference / name)
            for name in SHARED_FILES:
                if (Path(shared_dir) / name).is_file():
                    shutil.copy2(Path(shared_dir) / name, reference / name)
            mark.write_text(version, "utf-8")
        if not (self.folder / ".git").exists():
            self._git("init", "-q")
            self._git("add", "-A")
            self._git("-c", "user.name=Codoh", "-c", "user.email=codoh@localhost",
                      "commit", "-q", "-m", "Codoh's mods")  # fmt: skip
        return self.folder

    def _git(self, *args: str) -> None:
        try:
            subprocess.run(["git", "-C", str(self.folder), *args], capture_output=True,
                           timeout=30, creationflags=NO_WINDOW, check=False)  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            log.warning("git didn't run in the mods folder", exc_info=True)

    def customize(self, manager, words: str, chat_id: str = "") -> dict:
        """Settings > Customize, or Abdoh asked (`ACTION codoh: customize`): a chat in the mods
        folder (a new one, or `chat_id` again) with the brief and the user's words.
        {ok, chat, folder} or {ok: False, error}."""
        from abdoh_core.web import SHARED_WEB_DIR
        from codoh import __version__

        words = " ".join(str(words or "").split())
        if not words:
            return {"ok": False, "error": "Say what you'd like to change."}
        if self.why_not:
            return {"ok": False, "error": self.why_not}
        layout = getattr(manager, "layout", None)
        if layout is not None and not chat_id and (done := self_layout.wish(layout, words)):
            return {"ok": True, "chat": "", "said": done}
        try:
            folder = self.prepare(__version__, WEB_DIR, SHARED_WEB_DIR)
        except OSError as e:
            return {"ok": False, "error": f"Couldn't make the mods folder: {e}"}
        chat, text = str(chat_id or ""), words
        if not chat:
            made = manager.new_chat(str(folder))
            if not made.get("ok"):
                return made
            chat, text = made["chat"]["id"], self.brief(words)
            try:
                manager.rename(chat, f"Customize: {words[:40]}")
            except Exception:
                log.debug("Codoh: couldn't name the Customize chat", exc_info=True)
        sent = manager.send(chat, text)
        if not sent.get("ok", True):
            return {"ok": False, "error": sent.get("error") or "Couldn't send it."}
        return {"ok": True, "chat": chat, "folder": str(folder)}

    @staticmethod
    def brief(words: str) -> str:
        words = " ".join(str(words or "").split())
        return BRIEF.replace("{cant}", CANT).replace("{words}", words)
