# ruff: noqa: E501 (the page's own lines)
"""Codoh's pages when answers come late: after you went to another chat, file or terminal."""

from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from codoh.ui.api import CodohApi
from codoh.ui.app import WEB_DIR

node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
DESKTOP = (WEB_DIR / "codoh.js").read_text(encoding="utf-8")
PHONE = (WEB_DIR.parents[1] / "phone/web/codoh.js").read_text(encoding="utf-8")

# `call` answers when the test says so: asked[n].answer(what)
LATE = """
const asked = [];
const call = (...args) => new Promise((answer) => asked.push({ args, answer }));
const soon = () => new Promise((r) => setImmediate(r));
const q = (x) => JSON.stringify(x);
const el = (tag, attrs, ...kids) => ({ tag, attrs, text: kids.flat(9).join(""), isConnected: true });
const box = () => ({ children: [], isConnected: true, scrollHeight: 0, scrollTop: 0, clientHeight: 0,
  append(...k) { this.children.push(...k); }, replaceChildren(...k) { this.children = k.filter(Boolean); } });
"""


def functions(source: str, *names: str) -> str:
    found = []
    for name in names:
        match = re.search(rf"^  (?:async )?function {name}\(.*?^  \}}\n", source, re.S | re.M)
        assert match, name
        found.append(match.group())
    return "\n".join(found)


def run(*parts: str) -> list[str]:
    script = LATE + "\n".join(parts[:-1]) + "\n(async () => {" + parts[-1] + "})();"
    done = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.split("\n")[:-1]


TERMINAL = """
let timers = 0;
const setTimeout = () => { timers += 1; return 1; }, clearTimeout = () => { timers = 0; };
const out = box(), $ = (s) => (s === "#cx-term-out" ? out : null);
const bufs = {}, termBuf = (c = C.chatId, t = C.termActiveId) => (bufs[c + t] = bufs[c + t] || { seq: 0, lines: [] });
const renderTerminalLine = (x) => x.text, renderTermTabs = () => {}, drawRunOffer = () => {}, findAgain = () => {}, paintActiveTerminal = () => {};
const C = { visible: true, chatId: "a", termChat: "a", termOpen: true, termActiveId: "t1", termTabs: [] };
"""


@node
def test_a_late_answer_doesnt_bring_the_last_terminal_back():
    """Before: another tab was tapped, and the one you left came back with its next lines."""
    assert run(
        TERMINAL,
        functions(DESKTOP, "syncTerminal"),
        """
        syncTerminal(); C.termActiveId = "t2"; syncTerminal();
        asked[1].answer({ ok: true, term_id: "t2", seq: 1, lines: [{ n: 1, text: "two" }] }); await soon();
        asked[0].answer({ ok: true, term_id: "t1", seq: 1, lines: [{ n: 1, text: "one" }] }); await soon();
        console.log(C.termActiveId, out.children.join(), timers);""",
    ) == ["t2 two 1"]


@node
def test_the_phones_terminal_writes_each_line_once():
    """Before: it asked every 0.7 s, answered or not, so on a slow network lines came twice."""
    assert run(
        """
        let timers = 0; const DEMO = false;
        const setTimeout = () => { timers += 1; return 1; }, clearTimeout = () => { timers = 0; };
        const out = box(), document = { getElementById: () => out };
        const P = { chatId: "a", open: true, tab: "terminal", term: { id: "t1", since: 0 } };""",
        functions(PHONE, "termPoll"),
        """
        termPoll(); termPoll();
        for (const one of asked) one.answer({ ok: true, lines: [{ n: 1, text: "hello" }] });
        await soon();
        console.log(out.children.map((x) => x.text).join(), P.term.since, timers);
        termPoll(); out.isConnected = false; asked[2].answer({ ok: true, lines: [{ n: 2, text: "late" }] });
        await soon(); console.log(out.children.length, timers);""",
    ) == ["hello 1 1", "1 0"]


@node
def test_a_late_file_or_folder_stays_out_of_the_next_chat():
    assert run(
        """
        const isWeb = () => false, isMarkdownFile = () => false, isDrawing = () => false;
        const MN = { isVideo: () => false, isPicture: () => false }, $ = () => null, drawTree = () => console.log("drawn");
        const C = { chatId: "a", chat: { folder: "A" }, treeFolder: "A", treeCache: new Map(), treeOpen: new Set(), pvData: new Map(), pvLoading: new Set() };""",
        functions(DESKTOP, "pvRead", "loadTree"),
        """
        const file = pvRead("readme.txt"); loadTree("");
        C.chatId = "b"; C.chat = { folder: "B" };
        asked[0].answer({ ok: true, lines: ["A's"] }); asked[1].answer({ ok: true, entries: [1] });
        console.log((await file).ok, C.pvData.size, C.treeCache.size);""",
    ) == ["false 0 0"]


@node
def test_the_phones_older_commits_come_once_and_only_to_their_own_chat():
    setup = """
        const list = box(), document = { getElementById: () => list }, skeleton = () => 0, icon = () => 0, empty = (t) => t;
        const repoBar = () => null, commitRow = (c) => c, LANES = 6;
        const P = { chatId: "a", chat: { folder: "A" }, hist: { commits: [1], more: true, search: "" } };
        list.className = "";"""
    assert run(
        setup,
        "const turns = {};",
        re.search(r"^  const asked = \{\};\n(  function latest.*?^  \}\n)", PHONE, re.S | re.M)
        .group(1)
        .replace("asked", "turns"),
        functions(PHONE, "drawHistory"),
        """
        drawHistory(true); drawHistory(true); console.log(asked.length);
        asked[0].answer({ ok: true, commits: [2, 3], more: true }); await soon();
        console.log(P.hist.commits.join());
        drawHistory(true); P.chatId = "b"; asked[1].answer({ ok: true, commits: [4] }); await soon();
        console.log(P.hist.commits.join());""",
    ) == ["1", "1,2,3", "1,2,3"]


@node
def test_mods_load_once_codoh_answers():
    """Before: the page was sometimes ready before Codoh was, and then no mod loaded at all."""
    mods = (WEB_DIR / "mods.js").read_text(encoding="utf-8")
    assert run(
        """
        const window = { addEventListener() {} }, location = { search: "" }, UP = null, PATHS = {};
        const sessionStorage = { getItem: () => null };
        const links = [], document = { readyState: "complete", head: { append: (x) => links.push(x) }, body: {},
          querySelectorAll: () => links.filter((x) => !x.gone).map((x) => ({ dataset: { mod: x.attrs["data-mod"] }, remove() { x.gone = true; } })) };
        class MutationObserver { observe() {} } const requestAnimationFrame = () => 0;
        const App = { api: null }, toast = (t) => console.log(t);
        console.error = () => {};
        const files = { "features.json": {}, "mods/good/mod.js?v=1": 'CodohMods.toast("good is on")', "mods/bad/mod.js?v=1": "throw new Error(1)" };
        const fetch = async (url) => ({ ok: url in files, status: 404, json: async () => files[url], text: async () => files[url] || "Not found" });""",
        """
        const ask = async (name) => (name === "codoh_mods" ? (App.api ? { calls: [], mods: [
          { id: "good", name: "Good", on: true, js: true, css: true, stamp: 1 },
          { id: "bad", name: "Bad", on: true, js: true, css: true, stamp: 1 },
          { id: "lost", name: "Lost", on: true, js: true, css: true, stamp: 1 }] } : null) : {});""",
        mods.replace("call(", "ask("),
        """
        await new Promise((r) => setTimeout(r, 120)); console.log("waiting");
        App.api = {}; await new Promise((r) => setTimeout(r, 150));
        console.log(links.filter((x) => x.tag === "link").map((x) => x.attrs["data-mod"] + (x.gone ? " gone" : "")).join());""",
    ) == ["waiting", "good is on", "The mod “Bad” broke and was turned off.", "good,bad gone,lost"]


def test_sharing_says_when_tailscale_wants_something(monkeypatch):
    page = (WEB_DIR / "settings.js").read_text(encoding="utf-8")
    share = page[page.index('call("phone_tailscale_share")') :][:400]
    assert 'call("open_link", r.link)' in share and "press Share again" in share
    assert "ts.running === false" in page

    class Asks:
        def __init__(self, **_):
            pass

        def share(self, port):
            return {"ok": False, "link": "https://login.tailscale.com/f/serve"}

        def state(self, port):
            return {"installed": True}

    monkeypatch.setattr("abdoh_core.phone.tailscale.Tailscale", Asks)
    api = CodohApi.__new__(CodohApi)
    api._phone, api._cfg = None, type("Cfg", (), {"phone_https_port": 1, "phone_port": 2})()
    monkeypatch.setattr(CodohApi, "phone_state", lambda self: {})
    said = api.phone_tailscale_share()
    assert not said["ok"] and said["link"].startswith("https://login.tailscale.com/")


def test_the_preview_follows_its_width_in_every_chat():
    drawn = re.search(r"^  function drawPreview\(.*?^  \}\n", DESKTOP, re.S | re.M).group()
    assert "C.pvPane !== pane" in drawn and "C.pvWatch.disconnect()" in drawn


def test_stopping_to_share_says_when_it_didnt_work(monkeypatch):
    class Stays:
        def __init__(self, **_):
            pass

        def unshare(self):
            return False

    monkeypatch.setattr("abdoh_core.phone.tailscale.Tailscale", Stays)
    monkeypatch.setattr(CodohApi, "phone_state", lambda self: {})
    api = CodohApi.__new__(CodohApi)
    api._phone, api._cfg = None, type("Cfg", (), {"phone_https_port": 1})()
    assert api.phone_tailscale_unshare()["ok"] is False


@node
def test_a_percent_sign_in_a_name_is_only_that():
    """Before: a link to "100%.md" stopped the page from drawing."""
    assert run(
        """const C = { chat: { folder: "C:/w" } }, chatFolder = () => "C:/w";""",
        functions(DESKTOP, "unescaped", "toRelPath"),
        """
        console.log(toRelPath("file:///C:/w/100%.md"), toRelPath("file:///C:/w/my%20notes.md"));""",
    ) == ["100%.md my notes.md"]


@node
def test_a_long_terminal_keeps_what_codoh_keeps():
    """Before: every line ever written stayed in the page, and it got slower and slower."""
    assert run(
        TERMINAL,
        "const TERM_LINES = 2000;",
        functions(DESKTOP, "syncTerminal"),
        """
        Object.defineProperty(out, "firstElementChild", { get: () => ({ remove() { out.children.shift(); } }) });
        for (let turn = 0; turn < 3; turn += 1) {
          syncTerminal();
          asked[turn].answer({ ok: true, term_id: "t1", seq: 1, lines: Array.from({ length: 1500 }, (_, i) => ({ n: turn * 1500 + i + 1, text: "x" })) });
          await soon();
        }
        const kept = termBuf().lines;
        console.log(kept.length, out.children.length, kept[0].n, kept[1999].n);""",
    ) == ["2000 2000 2501 4500"]
