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
    assert world.codoh.remove_project(str(world.folder)) == {"ok": True, "chats": 0, "stopped": 0}
    assert world.codoh.state()["folders"] == []


# ----- story 235: chats named by AI -----


from abdoh.codoh import titles  # noqa: E402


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


from abdoh.codoh import mentions  # noqa: E402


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


from abdoh.codoh import workspace  # noqa: E402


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
