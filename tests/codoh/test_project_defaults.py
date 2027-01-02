"""What a project's new chats start with (ABDOH_EPIC_27.md): counted wherever a chat starts."""

from codoh.engine import voice
from codoh.phone import views
from tests.codoh._helpers import OPUS, codoh_world  # noqa: F401

CHOSEN = {"account": "chatgpt", "model": "gpt-6.2-mini", "name": "GPT-6.2 Mini", "mode": "plan",
          "effort": "high", "where": "auto"}  # fmt: skip


def start(world, **told):
    made = world.codoh.new_chat(str(world.project), **told)
    chat = made["chat"]
    return tuple(chat[k] or "" for k in ("account", "model", "mode", "effort", "where")), made


def test_without_them_everything_is_as_before(world):  # noqa: F811
    got, made = start(world)
    assert got == ("claude", "", "ask", "", "local") and "note" not in made
    assert "defaults" not in world.codoh.state()["folders"][0]


def test_a_new_chat_takes_them_but_what_it_was_told_counts_more(world):  # noqa: F811
    world.chatgpt = True
    folder = str(world.project)
    assert world.codoh.project_defaults(folder, {**CHOSEN, "junk": 1})["defaults"] == CHOSEN
    assert start(world)[0] == ("chatgpt", "gpt-6.2-mini", "plan", "high", "auto")
    assert start(world, account="claude", model="opus")[0][:3] == ("claude", "opus", "plan")
    assert start(world, mode="full")[0][:3] == ("chatgpt", "gpt-6.2-mini", "full")
    # the folder written another way, by voice, and from the phone
    other = folder.replace("\\", "/") + "/"
    assert world.codoh.new_chat(other)["chat"]["model"] == "gpt-6.2-mini"
    voice.act(world.codoh, f"new | {folder}")
    latest = max(world.codoh.store.chats(), key=lambda c: c["created"])
    assert latest["mode"] == "plan"
    folder_row = next(f for f in views.home(world.codoh)["folders"] if f["path"] == folder)
    assert folder_row["defaults"]["name"] == "GPT-6.2 Mini"
    assert views.new_chat(world.codoh, folder, "")["note"] == ""
    # again as usual
    assert world.codoh.project_defaults(folder, {})["defaults"] == {}
    assert start(world)[0] == ("claude", "", "ask", "", "local")


def test_only_some_and_nothing_unknown(world):  # noqa: F811
    folder = str(world.project)
    kept = world.codoh.project_defaults(folder, {"mode": "wild", "effort": "", "account": "x"})
    assert kept["defaults"] == {"effort": ""}  # the model's own effort, also with another usual
    world.cfg.default_effort = "max"
    assert start(world)[0][3] == ""
    world.codoh.project_defaults(folder, None)
    assert start(world)[0][3] == "max"


def test_a_model_or_plan_thats_gone_doesnt_stop_it(world):  # noqa: F811
    world.chatgpt = True
    world.codoh.project_defaults(str(world.project), CHOSEN)
    world.codex_models = world.codex_models[:1]
    got, made = start(world)
    assert got == ("chatgpt", "", "plan", "", "auto") and "GPT-6.2 Mini isn't there" in made["note"]
    world.chatgpt = False
    got, made = start(world)
    assert got[:3] == ("claude", "", "plan") and "ChatGPT isn't ready" in made["note"]
    gone = {"account": "claude", "model": "opus", "name": "Opus"}
    world.codoh.project_defaults(str(world.project), gone)
    assert "note" not in start(world)[1]
    world.codoh.claude_models = []  # not asked yet: no reason to doubt it
    assert start(world)[0][1] == "opus"
    world.codoh.claude_models = [{**OPUS, "id": "opus-6"}]
    assert "Opus isn't there" in start(world)[1]["note"]


def test_a_damaged_file_is_no_defaults(world):  # noqa: F811
    world.codoh.store.root.mkdir(parents=True, exist_ok=True)
    (world.codoh.store.root / "defaults.json").write_text('["x"]')
    assert start(world)[0][0] == "claude"
