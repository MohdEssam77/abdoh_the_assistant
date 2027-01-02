"""Codoh, epic 17 (ABDOH_EPIC_17.md): removing a project, AI names, @ mentions, routing messages
written while Codoh works, and more. The fakes are test_codoh_manager.py's."""

import pytest

from tests.test_codoh_manager import World


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# ----- story 233: removing a project removes its chats -----


def test_removing_a_project_deletes_its_chats_and_stops_the_running_one(world, tmp_path):
    codoh = world.codoh
    first, second = world.chat(), world.chat()
    other = tmp_path / "other"
    other.mkdir()
    kept = codoh.new_chat(str(other))["chat"]["id"]
    assert codoh.send(first, "fix the bug")["ok"]  # it runs now
    engine = world.engines[0]
    (world.folder / "keep.txt").write_text("mine", encoding="utf-8")

    # the path as typed differently (case, slashes) is the same project
    done = codoh.remove_project(str(world.folder).upper().replace("\\", "/"))

    assert done.pop("undo")
    assert done == {"ok": True, "chats": 2, "stopped": 1}
    assert engine.closed
    state = codoh.state()
    assert [c["id"] for c in state["chats"]] == [kept]
    assert all(f["path"] != str(world.folder) for f in state["folders"])
    assert codoh.chat(second)["ok"] is False
    assert (world.folder / "keep.txt").read_text(encoding="utf-8") == "mine"  # files untouched
    # it stays gone after a restart (a new Codoh on the same store)
    again = world.make().state()
    assert [c["id"] for c in again["chats"]] == [kept]


def test_removing_a_project_without_chats(world):
    world.codoh.open_folder(str(world.folder))
    done = world.codoh.remove_project(str(world.folder))
    assert (done["ok"], done["chats"], done["stopped"]) == (True, 0, 0)
    assert [f["name"] for f in world.codoh.state()["folders"]] == ["No project"]  # always there


# ----- story 235: chats named by AI -----


from codoh.engine import titles  # noqa: E402


class FakeAI:
    def __init__(self, reply="Fix the daily forecast summary", fail=False, gate=None):
        self.reply, self.fail, self.gate = reply, fail, gate
        self.prompts = []

    def __call__(self, prompt, seconds):
        if self.gate is not None:
            self.gate.wait(5)
        self.prompts.append(prompt)
        if self.fail:
            raise RuntimeError("no AI")
        return self.reply


def named(world):
    for thread in list(world.codoh._namers):
        thread.join(5)


def title(world, chat_id):
    return next(c for c in world.codoh.state()["chats"] if c["id"] == chat_id)


def test_quick_names_drop_greetings_requests_mentions_and_paths():
    assert titles.quick("Hi, can you please fix the login bug") == "Fix the login bug"
    assert titles.quick("@opus look at src/app/forecast.ts and fix it") == (
        "Look at forecast.ts and fix it"
    )
    long = titles.quick("please " + "refactor the whole settings page " * 4)
    assert len(long) <= 49 and long.endswith("…") and not long.endswith(" …")


def test_ai_names_are_cleaned():
    assert (
        titles.clean('Title: "Fix numbered sub-lists in Codoh."')
        == "Fix numbered sub-lists in Codoh"
    )
    assert titles.clean("**add dark mode** 🌙\nbecause the user asked") == "Add dark mode"
    assert titles.clean("one two three four five six seven eight") == "One two three four five six"
    assert len(titles.clean("x" * 200)) <= 48
    assert titles.clean("...") == "" and titles.clean("") == ""


def test_vague_first_messages():
    assert titles.vague("continue") and titles.vague("look at this") and titles.vague("@opus hi")
    assert not titles.vague("fix the empty days in the daily forecast")


def test_a_chat_gets_a_quick_name_then_the_ai_one(world):
    codoh = world.codoh
    gate = __import__("threading").Event()
    codoh.ask_ai = ai = FakeAI(gate=gate)
    chat = world.chat()
    assert codoh.send(chat, "Hey, please fix the empty days in the daily forecast card")["ok"]
    # the send didn't wait for the AI: the quick name is there now
    assert title(world, chat)["title"] == "Fix the empty days in the daily forecast card"
    assert title(world, chat)["title_by"] == "quick"
    gate.set()
    named(world)
    assert title(world, chat)["title"] == "Fix the daily forecast summary"
    assert title(world, chat)["title_by"] == "ai"
    assert "fix the empty days" in ai.prompts[0]
    assert codoh.store.load(chat)["title"] == "Fix the daily forecast summary"  # saved


def test_a_vague_message_waits_for_the_answer(world):
    codoh = world.codoh
    codoh.ask_ai = ai = FakeAI(reply="Explain the retry loop")
    codoh.name_poll = 0.01
    chat = world.chat()
    assert codoh.send(chat, "look at this")["ok"]
    engine = world.engines[0]
    engine.on_event({"type": "text", "delta": "This retry loop backs off twice as long each time."})
    engine.on_event({"type": "done", "ok": True})
    named(world)
    assert "backs off" in ai.prompts[0]
    assert title(world, chat)["title"] == "Explain the retry loop"


def test_the_users_name_wins_and_a_failing_ai_keeps_the_quick_name(world):
    codoh = world.codoh
    gate = __import__("threading").Event()
    codoh.ask_ai = FakeAI(gate=gate)
    chat = world.chat()
    codoh.send(chat, "add a settings page for the units")
    assert codoh.rename(chat, "Units")["ok"]
    gate.set()
    named(world)
    assert title(world, chat)["title"] == "Units" and title(world, chat)["title_by"] == "user"

    codoh.ask_ai = FakeAI(fail=True)
    other = world.chat()
    codoh.send(other, "add a settings page for the units")
    named(world)
    assert title(world, other)["title"] == "Add a settings page for the units"

    codoh.ask_ai = FakeAI(reply="🙂")  # garbage: no name
    third = world.chat()
    codoh.send(third, "add a settings page for the units")
    named(world)
    assert title(world, third)["title_by"] == "quick"


def test_name_it_with_ai_from_the_menu(world):
    codoh = world.codoh
    chat = world.chat()
    codoh.send(chat, "add a settings page for the units")
    codoh.rename(chat, "mine")
    assert codoh.name_with_ai(chat)["ok"] is False  # no AI ready
    codoh.ask_ai = FakeAI(reply="Units settings page")
    assert codoh.name_with_ai(chat) == {"ok": True, "title": "Units settings page"}
    assert title(world, chat)["title_by"] == "ai"


# ----- story 236: @ points at files and folders -----


from codoh.engine import mentions  # noqa: E402


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / "src" / "app").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "src" / "app" / "main.py").write_text(
        "\n".join(f"line {n}" for n in range(1, 301)), encoding="utf-8"
    )
    (root / "README.md").write_text("# hi", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    return root


def test_mentions_are_files_and_folders_inside_the_project(project):
    text = (
        "Look at @src/app/main.py, @docs/ and @README.md:1 please. Mail me at a@b.com, "
        "keep @dataclass, ask @sam, and not @../secret.txt or @C:/Windows/win.ini "
        "or @src/app/gone.py. Again @src/app/main.py."
    )
    found = mentions.find(project, text)
    assert [(m["path"], m["kind"], m["start"]) for m in found] == [
        ("src/app/main.py", "file", 0),
        ("docs/", "folder", 0),
        ("README.md", "file", 1),
    ]
    first = found[0]
    assert text[first["at"] : first["at"] + first["length"]] == "@src/app/main.py"
    assert mentions.starts_with_one(project, "@src/app/main.py fix it")
    assert not mentions.starts_with_one(project, "@opus fix it")


def test_the_prompt_gets_the_paths_and_the_lines_of_a_range(project):
    extra = mentions.appendix(project, "fix @src/app/main.py:3-5 and see @docs")
    assert "Files the user pointed at" in extra
    assert "- src/app/main.py, lines 3-5:\n```\nline 3\nline 4\nline 5\n```" in extra
    assert "- docs/ (a folder)" in extra
    long = mentions.appendix(project, "@src/app/main.py:1-300")
    assert "(the first 200)" in long and "line 200" in long and "line 201" not in long
    assert mentions.appendix(project, "no mentions here, user@example.com") == ""


def test_a_message_with_mentions_reaches_the_agent_with_the_list(world):
    codoh = world.codoh
    (world.folder / "app.py").write_text("print('hi')\n", encoding="utf-8")
    chat = world.chat()
    assert codoh.send(chat, "@app.py why does it print hi?")["ok"]  # a file, not a model
    engine = world.engines[0]
    assert engine.sent[0].startswith("@app.py why does it print hi?")
    assert "Files the user pointed at" in engine.sent[0] and "- app.py" in engine.sent[0]
    user = [i for i in codoh.chat(chat)["items"] if i["kind"] == "user"][-1]
    assert user["mentions"][0]["path"] == "app.py"


def test_the_picker_lists_files_and_folders(world):
    (world.folder / "src").mkdir()
    (world.folder / "src" / "a.py").write_text("", encoding="utf-8")
    (world.folder / "node_modules").mkdir()
    (world.folder / "node_modules" / "x.js").write_text("", encoding="utf-8")
    got = world.codoh.paths(str(world.folder))
    assert got["ok"] and "src/a.py" in got["files"] and "src/" in got["folders"]
    assert not any(p.startswith("node_modules") for p in got["files"] + got["folders"])


# ----- story 237: Markdown files read as documents -----


from codoh.engine import workspace  # noqa: E402


def test_a_document_is_read_whole_up_to_its_cap(tmp_path):
    (tmp_path / "README.md").write_text("# Hi\n" + "x" * 10, encoding="utf-8")
    got = workspace.read_document(tmp_path, "README.md")
    assert got["ok"] and got["text"].startswith("# Hi") and not got["truncated"]
    (tmp_path / "big.md").write_bytes(b"y" * (workspace.MAX_DOC_BYTES + 10))
    big = workspace.read_document(tmp_path, "big.md")
    assert big["truncated"] and len(big["text"]) == workspace.MAX_DOC_BYTES
    assert not workspace.read_document(tmp_path, "../outside.md")["ok"]


def test_project_pictures_come_as_data_urls_inside_the_project_only(tmp_path):
    root = tmp_path / "proj"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "shot.png").write_bytes(b"\x89PNG fake")
    (tmp_path / "secret.png").write_bytes(b"\x89PNG secret")
    (root / "notes.txt").write_text("not a picture", encoding="utf-8")
    got = workspace.read_image(root, "docs/shot.png")
    assert got["ok"] and got["url"].startswith("data:image/png;base64,")
    assert not workspace.read_image(root, "../secret.png")["ok"]
    assert not workspace.read_image(root, str(tmp_path / "secret.png"))["ok"]
    assert not workspace.read_image(root, "notes.txt")["ok"]
    (root / "huge.png").write_bytes(b"0" * (workspace.MAX_IMAGE_BYTES + 1))
    assert "5 MB" in workspace.read_image(root, "huge.png")["error"]
    assert workspace.read_image(root, "docs/shot.png#dark")["ok"]  # as a Markdown file may say it
    assert workspace.read_image(root, "docs/shot.png?raw=true")["ok"]


# ----- story 238: source control -----


def _git_repo(folder):
    import subprocess

    for args in (["init", "-q", "-b", "main"], ["config", "user.name", "T"],
                 ["config", "user.email", "t@example.com"]):  # fmt: skip
        subprocess.run(["git", "-C", str(folder), *args], check=True)
    (folder / "a.txt").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(folder), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(folder), "commit", "-q", "-m", "feat: a"], check=True)


@pytest.mark.skipif(__import__("shutil").which("git") is None, reason="no git")
def test_discarding_while_a_chat_works_there_asks_first(world):
    codoh = world.codoh
    _git_repo(world.folder)
    (world.folder / "a.txt").write_text("changed\n", encoding="utf-8")
    chat = world.chat()
    codoh.send(chat, "fix the bug")  # it runs now
    asked = codoh.git_op(str(world.folder), "", "discard", {"all": True})
    assert asked == {
        "ok": False,
        "busy": True,
        "error": "Codoh is working in this folder: stop it first?",
    }
    assert codoh.git_op(str(world.folder), "", "status", {})["ok"]  # reading is fine
    done = codoh.git_op(str(world.folder), "", "discard", {"all": True, "force_busy": True})
    assert done["ok"] and (world.folder / "a.txt").read_text(encoding="utf-8") == "a\n"
    assert not codoh.git_op(str(world.folder), "../x", "status", {})["ok"]


@pytest.mark.skipif(__import__("shutil").which("git") is None, reason="no git")
def test_abdohs_ai_writes_the_commit_message_in_the_repos_style(world):
    codoh = world.codoh
    _git_repo(world.folder)
    assert not codoh.git_op(str(world.folder), "", "ai_message", {})["ok"]  # no AI
    codoh.ask_ai = ai = FakeAI(reply="```\nfeat: add b.\n```")
    assert not codoh.git_op(str(world.folder), "", "ai_message", {})["ok"]  # nothing changed
    (world.folder / "b.txt").write_text("b\n", encoding="utf-8")
    codoh.git_op(str(world.folder), "", "stage", {"all": True})
    got = codoh.git_op(str(world.folder), "", "ai_message", {})
    assert got == {"ok": True, "message": "feat: add b"}
    assert "- feat: a" in ai.prompts[0] and "b.txt" in ai.prompts[0]


# ----- story 240: talk to Codoh while it works -----

from codoh.engine import side as codoh_side  # noqa: E402
from codoh.engine import triage  # noqa: E402
from codoh.engine.manager import Chat  # noqa: E402
from tests.test_codoh_manager import items  # noqa: E402


def busy(world, text="fix the bug"):
    """A chat whose reply runs, with route work done at once."""
    codoh = world.codoh
    codoh._background = lambda work: work()
    chat = world.chat()
    assert codoh.send(chat, text)["ok"]
    return codoh, chat, world.engines[0]


def user(codoh, chat, text):
    return next(i for i in items(codoh, chat, "user") if i["text"] == text)


def test_the_quick_rules_route_the_obvious_ones():
    assert triage.rules("thanks!") == "noted"
    assert triage.rules("ok") == "noted"
    assert triage.rules("👍") == "noted"
    assert triage.rules("looks good") == "noted"
    assert triage.rules("after that, run the linter") == "after"
    assert triage.rules("bump the version when you're done") == "after"
    assert triage.rules("stop") == "stop"
    assert triage.rules("what are you doing now?") == "side"
    assert triage.rules("why did you change that file?") == "side"
    assert triage.rules("also update the tests") is None
    assert triage.rules("") is None


def test_the_ai_answer_is_parsed_and_anything_unclear_is_queued():
    assert triage.parse('{"route": "steer", "why": "adds to it"}') == ("steer", "adds to it")
    assert triage.parse('Sure! ```json\n{"route":"side","why":"a question"}\n```') == (
        "side",
        "a question",
    )
    assert triage.parse("noted") == ("noted", "")
    assert triage.parse('{"route": "stop"}') is None  # Auto never stops it
    assert triage.parse("no idea") is None
    assert triage.decide("rename it", lambda p, s: "hmm") == ("after", "unclear")
    assert triage.decide("rename it", None) == ("after", "no AI")

    def slow(prompt, seconds):
        import time

        time.sleep(1)
        return '{"route": "steer"}'

    assert triage.decide("rename it", slow, seconds=0.1) == ("after", "slow")
    asked = []
    route = triage.decide(
        "also rename it", lambda p, s: asked.append(p) or '{"route":"steer","why":"x"}'
    )
    assert route == ("steer", "x") and "also rename it" in asked[0]


def test_a_soft_steer_waits_for_a_safe_point_and_carries_on_without_stopped(world):
    codoh, chat, engine = busy(world)
    engine.on_event({"type": "tool", "id": "t1", "name": "Edit", "input": {"file_path": "a.py"}})
    codoh.send(chat, "then run them all")  # queued: it waits for the end, and stays
    assert codoh.send(chat, "also update the docs", route="steer")["route"] == "steer"
    assert codoh.send(chat, "and the changelog", route="steer")["ok"]
    assert not engine.interrupted  # a tool runs: not in the middle of an edit
    assert user(codoh, chat, "also update the docs")["state"] == "pending"

    engine.on_event({"type": "tool_result", "id": "t1", "ok": True, "output": ""})
    assert engine.interrupted  # the safe point
    engine.on_event({"type": "done", "ok": True, "stopped": True})

    said = engine.sent[-1]
    assert said.startswith("(While you worked, the user added:")
    assert "«also update the docs» and «and the changelog»" in said  # together
    assert "Stopped." not in [i["text"] for i in items(codoh, chat, "note")]
    got = codoh.chat(chat)
    assert got["running"] and got["queued"] == ["then run them all"]  # the queue kept
    assert user(codoh, chat, "also update the docs")["reaction"] == "👀"

    engine.on_event({"type": "done", "ok": True})
    assert user(codoh, chat, "also update the docs")["state"] == "done"  # ✅
    assert engine.sent[-1] == "then run them all"


def test_a_native_steer_goes_at_once(world):
    codoh, chat, engine = busy(world)
    steered = []
    engine.steer = lambda text: steered.append(text) or True
    codoh.send(chat, "use pathlib", route="steer")
    assert steered == ["use pathlib"] and not engine.interrupted
    assert user(codoh, chat, "use pathlib")["state"] == "delivered"
    engine.on_event({"type": "done", "ok": True})
    assert user(codoh, chat, "use pathlib")["reaction"] == "✅"


def test_codex_without_turn_steer_falls_back_to_a_soft_steer():
    from abdoh_core.ai.agents.appserver import AppServerError
    from abdoh_core.ai.agents.codex import CodexChat

    class Server:
        calls = 0

        def request(self, method, params=None, timeout=30.0):
            Server.calls += 1
            assert method == "turn/steer" and params["expectedTurnId"] == "turn-1"
            raise AppServerError("unknown method", code=-32601)

    agent = CodexChat.__new__(CodexChat)
    import threading

    agent._lock = threading.Lock()
    agent.busy, agent._turn, agent._no_steer, agent.session_id = True, "turn-1", False, "th"
    agent._server = Server()
    agent.alive = lambda: True
    assert agent.steer("also this") is False
    assert agent.steer("and this") is False and Server.calls == 1  # not asked again


def test_a_steer_while_an_approval_waits_joins_its_card(world):
    codoh, chat, engine = busy(world)
    notes = []
    engine.answer = lambda rid, allow, data=None, rules=None, note="": notes.append((allow, note))
    engine.on_event({"type": "approval", "id": "r1", "tool": "Bash", "input": {"command": "rm x"}})
    codoh.send(chat, "use git rm instead", route="steer")
    card = items(codoh, chat, "approval")[-1]
    assert user(codoh, chat, "use git rm instead")["state"] == "on_card"
    assert card["notes"] == [user(codoh, chat, "use git rm instead")["id"]]
    assert not engine.interrupted
    codoh.answer(chat, card["id"], "deny")
    assert notes == [(False, "The user added: «use git rm instead»")]
    assert user(codoh, chat, "use git rm instead")["state"] == "delivered"


def test_an_allowed_card_sends_its_note_after_the_tool(world):
    codoh, chat, engine = busy(world)
    engine.on_event({"type": "tool", "id": "t1", "name": "Bash", "input": {"command": "ls"}})
    engine.on_event({"type": "approval", "id": "r1", "tool": "Bash", "input": {"command": "ls"},
                     "tool_use_id": "t1"})  # fmt: skip
    codoh.send(chat, "and show hidden files", route="steer")
    codoh.answer(chat, items(codoh, chat, "approval")[-1]["id"], "allow")
    assert user(codoh, chat, "and show hidden files")["state"] == "pending"
    assert not engine.interrupted
    engine.on_event({"type": "tool_result", "id": "t1", "ok": True, "output": ""})
    assert engine.interrupted


def test_acknowledgements_are_noted_and_nothing_is_sent(world):
    codoh, chat, engine = busy(world)
    assert codoh.send(chat, "thanks!")["route"] == "noted"
    item = user(codoh, chat, "thanks!")
    assert item["reaction"] == "👍" and item["route_by"] == "auto"
    assert engine.sent == ["fix the bug"] and codoh.chat(chat)["queued"] == []


def test_auto_asks_the_ai_and_shows_deciding_until_then(world):
    codoh, chat, engine = busy(world)
    later = []
    codoh._background = later.append  # held, so "Deciding" shows
    codoh.ask_ai = lambda prompt, seconds: '{"route": "steer", "why": "adds to it"}'
    assert codoh.send(chat, "rename it to Foo")["route"] == "auto"
    assert user(codoh, chat, "rename it to Foo")["state"] == "deciding"
    codoh._background = lambda work: work()
    later[0]()
    item = user(codoh, chat, "rename it to Foo")
    assert item["route"] == "steer" and item["why"] == "adds to it"
    assert engine.interrupted  # soft: nothing runs, so now


def test_a_side_question_is_answered_without_disturbing_the_agent(world):
    codoh, chat, engine = busy(world)
    codoh.ask_ai = lambda prompt, seconds: "Porcelain v2 gives ahead/behind in one call."
    codoh.send(chat, "why porcelain v2?", route="side")
    side = items(codoh, chat, "side")[-1]
    assert side["parent"] == user(codoh, chat, "why porcelain v2?")["id"]
    assert side["state"] == "done" and side["tier"] == "ai" and "ahead/behind" in side["text"]
    assert user(codoh, chat, "why porcelain v2?")["reaction"] == "💬"
    assert not engine.interrupted and engine.sent == ["fix the bug"]

    engine.on_event({"type": "done", "ok": True})
    codoh.send(chat, "now commit")
    assert "answered on the side" in engine.sent[-1]  # one line, so it isn't surprised
    assert "«why porcelain v2?»" in engine.sent[-1]

    assert codoh.side_to_agent(chat, side["id"], "tell")["ok"]  # running: added to the task
    assert items(codoh, chat, "side")[-1]["sent"] == "tell"


def test_a_side_question_that_needs_the_code_gets_a_read_only_helper(world, monkeypatch):
    codoh, chat, engine = busy(world)
    codoh.ask_ai = lambda prompt, seconds: "NEED_CODE"
    monkeypatch.setattr(codoh_side, "HELPER_SECONDS", 2.0)
    made = []

    class Helper:
        def __init__(self, on_event):
            self.on_event, self.closed = on_event, False

        def send(self, text):
            assert "read-only helper" in text
            self.on_event({"type": "text", "delta": "It's in src/"})
            self.on_event({"type": "text", "delta": "app.py."})
            self.on_event({"type": "done", "ok": True})

        def close(self):
            self.closed = True

    def spawn(chat_, model, mode, on_event, effort=None):
        made.append((model, mode))
        helper = Helper(on_event)
        made.append(helper)
        return helper

    codoh._spawn_worker_agent = spawn
    codoh.send(chat, "where is the main loop?", route="side")
    side = items(codoh, chat, "side")[-1]
    assert side["text"] == "It's in src/app.py." and side["tier"] == "helper"
    assert made[0][1] == "plan" and made[0][0]["model"] == "haiku"  # quickest, Plan only
    assert made[1].closed  # closed when done
    assert codoh._chat(chat).helper is None


def test_the_side_helper_may_read_but_never_change_anything():
    may = codoh_side.may_do
    assert may("Read", {"file_path": "pyproject.toml"}) and may("Grep", {}) and may("Glob", {})
    assert may("Bash", {"command": "Get-ChildItem -Force | Select-Object Name"})
    assert may("Bash", {"command": "git log --oneline -5"})
    assert may("Bash", {"command": "Get-ChildItem -Recurse | Where-Object { $_.Length -gt 1 }"})
    assert may("run_command", {"command": "rg -n python_requires"})
    assert not may("Edit", {"file_path": "a.py"}) and not may("Write", {})
    assert not may("delete_file", {})
    # a connector's tools, by their own names: only the ones that read
    for name in ("mcp__mail__search_messages", "mcp__github__get_issue", "list_posts", "WebFetch"):
        assert may(name, {}), name
    for name in ("mcp__mail__send_email", "mcp__github__create_issue", "mcp__bank__pay",
                 "NotebookEdit", "MultiEdit", "get_or_create_label", "something", ""):  # fmt: skip
        assert not may(name, {}), name
    assert may("Bash", {"command": "Get-ChildItem | Where-Object { $_.Name -like '*.py' }"})
    for cmd in (
        "rm -rf src",
        "Remove-Item x",
        "git commit -m x",
        "git push",
        "echo hi > a.txt",
        "Get-ChildItem | ForEach-Object { Remove-Item $_ }",
        "ls; del x",
        "npm install",
        "Get-ChildItem | Where-Object { $_.Delete() }",
        "find . -delete",
        "$null = Remove-Item x",
        "$cmd = 'rm x'; & $cmd",
        "Get-ChildItem | ForEach-Object { $_.IsReadOnly = $false }",
        "git diff --output=notes.md",
        "git log --output notes.md",
        "rg --pre ./run.sh x",
        "",
        "git",
    ):
        assert not may("Bash", {"command": cmd}), cmd


def test_the_side_helper_answers_its_agents_questions(world, monkeypatch):
    codoh, chat, engine = busy(world)
    codoh.ask_ai = lambda prompt, seconds: "NEED_CODE"
    monkeypatch.setattr(codoh_side, "HELPER_SECONDS", 2.0)
    answers = []

    class Helper:
        def __init__(self, on_event):
            self.on_event = on_event

        def answer(self, request_id, allow, data=None, note=""):
            answers.append((request_id, allow, data))

        def send(self, text):
            for n, cmd in (("1", "ls"), ("2", "rm x")):
                ask = {"type": "approval", "id": n, "tool": "Bash", "input": {"command": cmd}}
                self.on_event(ask)
            self.on_event({"type": "text", "delta": "Python 3.11."})
            self.on_event({"type": "done", "ok": True})

        def close(self):
            pass

    codoh._spawn_worker_agent = lambda chat_, model, mode, on_event, effort=None: Helper(on_event)
    codoh.send(chat, "which python?", route="side")
    assert answers == [("1", True, {"command": "ls"}), ("2", False, None)]
    assert items(codoh, chat, "side")[-1]["text"] == "Python 3.11."


def test_a_queued_message_waits_while_it_is_edited(world):
    codoh, chat, engine = busy(world)
    timers = []
    codoh._timer = lambda seconds, fn, args: timers.append((seconds, fn, args)) or Timer()
    codoh.send(chat, "list the files", route="after")
    entry = codoh.chat(chat)["queue_items"][0]
    assert codoh.queue_hold(chat, entry["id"], True)["ok"]
    engine.on_event({"type": "done", "ok": True})  # the reply ends while it's being edited
    assert engine.sent == ["fix the bug"] and codoh.chat(chat)["queued"] == ["list the files"]
    codoh.queue_edit(chat, entry["id"], "list the 3 longest files")  # kept: it goes now
    assert engine.sent[-1] == "list the 3 longest files"
    assert codoh.chat(chat)["queued"] == []
    assert timers and timers[0][0] > 100  # the hold lets go by itself, later


def test_a_dropped_edit_lets_the_queue_go(world):
    codoh, chat, engine = busy(world)
    codoh._timer = lambda seconds, fn, args: Timer()
    codoh.send(chat, "then test it", route="after")
    entry = codoh.chat(chat)["queue_items"][0]
    codoh.queue_hold(chat, entry["id"], True)
    engine.on_event({"type": "done", "ok": True})
    assert codoh.chat(chat)["queued"] == ["then test it"]
    codoh.queue_hold(chat, entry["id"], False)  # Esc: unchanged, it goes now
    assert engine.sent[-1] == "then test it"
    assert codoh.queue_hold(chat, entry["id"], True)["ok"] is False  # sent already


def test_a_forgotten_hold_lets_go_after_a_while(world):
    codoh, chat, engine = busy(world)
    timers = []
    codoh._timer = lambda seconds, fn, args: timers.append((fn, args)) or Timer()
    now = [1000.0]
    codoh._now = lambda: now[0]
    codoh.send(chat, "then lint", route="after")
    codoh.queue_hold(chat, codoh.chat(chat)["queue_items"][0]["id"], True)
    engine.on_event({"type": "done", "ok": True})
    assert codoh.chat(chat)["queued"] == ["then lint"]
    now[0] += 200
    fn, args = timers[0]
    fn(*args)  # the timer fires
    assert engine.sent[-1] == "then lint"


class Timer:
    daemon = False

    def start(self):
        pass


def test_stop_and_send_stops_then_sends(world):
    codoh, chat, engine = busy(world)
    codoh.send(chat, "queued one")
    assert codoh.send(chat, "do this instead", route="stop")["ok"]
    assert engine.interrupted
    engine.on_event({"type": "done", "ok": False, "stopped": True})
    assert engine.sent[-1] == "do this instead"
    assert codoh.chat(chat)["queued"] == ["queued one"]  # still waiting, not paused
    assert not codoh.chat(chat)["paused"]


def test_the_queue_edits_moves_and_goes_as_one_numbered_turn(world):
    codoh, chat, engine = busy(world)
    for text in ("lint it", "test it", "ship it"):
        codoh.send(chat, text, route="after")
    queue = codoh.chat(chat)["queue_items"]
    codoh.queue_edit(chat, queue[0]["id"], "lint everything")
    codoh.queue_move(chat, queue[2]["id"], 0)
    assert codoh.chat(chat)["queued"] == ["ship it", "lint everything", "test it"]
    engine.on_event({"type": "done", "ok": True})
    assert engine.sent[-1] == (
        "Here are my next messages, in order:\n1. ship it\n2. lint everything\n3. test it"
    )


def test_queue_send_now_steers_it(world):
    codoh, chat, engine = busy(world)
    codoh.send(chat, "and the readme", route="after")
    entry = codoh.chat(chat)["queue_items"][0]
    assert codoh.queue_send_now(chat, entry["id"])["route"] == "steer"
    assert codoh.chat(chat)["queued"] == [] and engine.interrupted


def test_stop_by_the_user_leaves_steers_not_sent_and_they_can_be_sent_later(world):
    codoh, chat, engine = busy(world)
    engine.on_event({"type": "tool", "id": "t1", "name": "Bash", "input": {"command": "ls"}})
    codoh.send(chat, "also this", route="steer")
    codoh.stop(chat)
    engine.on_event({"type": "done", "ok": False, "stopped": True})
    item = user(codoh, chat, "also this")
    assert item["state"] == "not_sent" and item["reaction"] == "✖"
    assert "Stopped." in [i["text"] for i in items(codoh, chat, "note")]
    assert codoh.reroute(chat, item["id"], "steer")["ok"]  # Send now: it starts a reply
    assert engine.sent[-1] == "also this"


def test_change_moves_a_message_elsewhere(world):
    codoh, chat, engine = busy(world)
    codoh.send(chat, "ok", route="noted")
    item = user(codoh, chat, "ok")
    assert codoh.reroute(chat, item["id"], "after")["ok"]
    assert codoh.chat(chat)["queued"] == ["ok"]
    assert user(codoh, chat, "ok")["state"] == "queued"  # hidden in the chat while it waits


def test_old_chats_load_with_what_was_on_its_way_not_sent():
    chat = Chat({"id": "c", "items": [
        {"id": "a", "kind": "user", "text": "x", "state": "pending", "rev": 1},
        {"id": "b", "kind": "user", "text": "y", "rev": 2},
        {"id": "s", "kind": "side", "text": "", "state": "thinking", "parent": "a", "rev": 3},
    ]})  # fmt: skip
    assert chat.by_id["a"]["state"] == "not_sent"
    assert "state" not in chat.by_id["b"]
    assert chat.by_id["s"]["state"] == "failed"
