"""What you say to Codoh, on a call or through Abdoh, and what changes (codoh/engine/voice.py)."""

import pytest

from codoh.config import load_config
from codoh.engine import app_settings, voice
from codoh.engine.calls import CallBrain
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


@pytest.fixture
def chat(world):
    """A chat with Claude Code, in full access with medium effort, and ChatGPT and Gemini there."""
    world.chatgpt = world.gemini = True
    world.codex_models = [
        {"id": "gpt-5.6-luna", "name": "GPT-5.6 Luna"},
        {"id": "gpt-5.6-astra", "name": "GPT-5.6 Astra"},
        {"id": "gpt-6.2-codex", "name": "GPT-6.2 Codex"},
    ]
    cid = world.new_chat()
    world.codoh.configure(cid, {"model": "claude:sonnet", "mode": "full", "effort": "medium"})
    return world.codoh._chat(cid)


def settings(chat):
    return tuple(chat.data.get(k) for k in ("account", "model", "mode", "effort", "where"))


@pytest.mark.parametrize(
    ("words", "changed"),
    [
        ("opus", {"model": "opus"}),
        ("switch it to GPT 5.6 Luna, please", {"account": "chatgpt", "model": "gpt-5.6-luna"}),
        ("astra", {"account": "chatgpt", "model": "gpt-5.6-astra"}),
        ("gpt-6.2-codex", {"account": "chatgpt", "model": "gpt-6.2-codex"}),
        ("gemini 4 neon", {"account": "gemini", "model": "gemini-4-neon-high"}),
        ("ChatGPT", {"account": "chatgpt", "model": ""}),
        ("default effort", {"effort": ""}),
        ("effort back to normal", {"effort": ""}),
        ("extra high effort", {"effort": "xhigh"}),
        ("maximum effort", {"effort": "max"}),
        ("ask first", {"mode": "ask"}),
        ("plan only, low effort", {"mode": "plan", "effort": "low"}),
        ("opus in the cloud, high", {"model": "opus", "where": "cloud", "effort": "high"}),
    ],
)
def test_what_you_say_changes_that_and_nothing_else(world, chat, words, changed):
    before = {k: chat.data.get(k) for k in ("account", "model", "mode", "effort", "where")}
    assert voice.act(world.codoh, f"set | {words}").said == ""
    now = {k: chat.data.get(k) for k in before}
    assert now == {**before, **changed}


def test_a_name_that_fits_two_models_is_asked_about(world, chat):
    before = settings(chat)
    said = voice.act(world.codoh, "set | gpt 5.6").said
    assert said == "Which one: GPT-5.6 Luna or GPT-5.6 Astra?" and settings(chat) == before
    assert "no model" in voice.act(world.codoh, "set | faster").said and settings(chat) == before


# ----- Codoh's own settings -----


@pytest.mark.parametrize(
    ("name", "words", "key", "value"),
    [
        ("mode of new chats", "full access", "default_mode", "full"),
        ("mode of new chats", "ask first", "default_mode", "ask"),
        ("effort of new chats", "extra high", "default_effort", "xhigh"),
        ("effort of new chats", "back to default", "default_effort", ""),
        ("where new chats run", "in the cloud", "run_where", "cloud"),
        ("where new chats run", "auto", "run_where", "auto"),
        ("spoken notices", "off", "voice_notify", False),
        ("spoken notice", "don't", "voice_notify", False),  # nearly its name
        ("hear my answer", "only when it asks", "listen_after_notice", "questions"),
        ("hear my answers", "no", "listen_after_notice", "off"),
        ("notices during calls", "off", "speak_during_calls", False),
        ("listen during calls", "no", "listen_during_calls", False),
        ("music during a notice", "just make it quieter", "media_while_talking", "duck"),
        ("music during a notice", "leave it alone", "media_while_talking", "nothing"),
        ("voice", "Windows", "tts_engine", "windows"),
        ("voice", "off", "tts_engine", "off"),
        ("voice speed", "a bit faster", "tts_rate", 205),
        ("when I send a message", "stay where I am", "after_send", "stay"),
        ("when I send a message", "go to the end", "after_send", "end"),
        ("when I send a message", "don't scroll down", "after_send", "stay"),
        ("logo of working chats", "let it spin", "working_logo", "turn"),
        ("logo of working chats", "keep still", "working_logo", "still"),
        ("logo of working chats", "breathe again", "working_logo", "breathe"),
        ("voice speed", "150", "tts_rate", 150),
        ("longest command", "2 hours", "command_limit_minutes", 120),
        ("longest command", "no limit", "command_limit_minutes", 0),
        ("go on when a limit resets", "no", "go_on_after_limit", False),
        ("steps without asking first", "yes please", "steps_at_once", True),
        ("theme", "the ocean one", "theme", "ocean"),
        ("theme", "abdoh dark", "theme", "abdoh-dark"),
    ],
)
def test_a_setting_said_is_saved(world, name, words, key, value):
    done = voice.act(world.codoh, f"setting | {name} | {words}")
    assert done.said == "" and done.done
    assert getattr(world.cfg, key) == value
    assert getattr(load_config(world.cfg.app_dir), key) == value


def test_a_setting_it_does_not_have_or_understand_is_said_and_nothing_changes(world):
    before = world.cfg.to_yaml_dict()
    wishes = ("openrouter key | abc", "spoken notices | purple", "theme | the shiny one", "voice")
    said = [voice.act(world.codoh, f"setting | {wish}").said for wish in wishes]
    assert "no setting called openrouter key" in said[0]
    assert said[1] == "I can set spoken notices to on or off."
    assert "ocean" in said[2] and "Say which" in said[3]
    assert world.cfg.to_yaml_dict() == before


def test_the_ai_is_told_every_setting_and_what_it_is_now(world):
    world.cfg.default_mode = "full"
    text = voice.wishes(world.codoh)
    assert "mode of new chats: full access now" in text and "ocean" in text
    for setting in app_settings.SETTINGS:
        assert setting.name in text and app_settings.find(setting.name) is setting


# ----- other chats -----


def test_another_chat_is_opened_by_its_name_and_the_page_shows_it(world):
    login, colours = world.new_chat(), world.new_chat()
    world.codoh.rename(login, "Fix the login page")
    world.codoh.rename(colours, "New colours")
    showing, shown = {"id": colours}, []
    answers = iter(["Sure.\nACTION: chat | the login chat", "Hm.\nACTION: chat | payments"])
    brain = CallBrain(
        world.codoh, lambda p, seconds=0: next(answers), chat=lambda: showing["id"],
        show=shown.append,
    )  # fmt: skip
    assert brain.respond("let's talk about the login chat").text == "Sure."
    assert shown == [login] and world.codoh.viewing == login
    assert "couldn't find a Codoh chat called payments" in brain.respond("and payments?").text
    assert shown == [login]


def test_a_chat_opens_beside_the_open_one(world):
    login, colours = world.new_chat(), world.new_chat()
    world.codoh.rename(login, "Fix the login page")
    world.codoh.rename(colours, "New colours")
    beside = lambda what, **how: voice.act(world.codoh, f"beside | {what}", chat=colours, **how)  # noqa: E731
    assert "only work in Codoh's window" in beside("login page").said  # no window: headless
    asked = []
    world.codoh.on_beside = asked.append
    assert beside("the login page").done == '"Fix the login page" is beside it now.'
    assert beside("swap").done == "Swapped."
    assert "the chat goes on" in beside("Close").done
    assert asked == [login, "swap", "close"]
    assert "the one that's open" in beside("new colours").said
    assert "couldn't find" in beside("payments").said
    assert "only work in Codoh's window" in beside("login page", by_phone=True).said
    assert len(asked) == 3


def test_the_open_chat_gets_a_new_name(world):
    cid = world.new_chat()
    done = voice.act(world.codoh, "rename | Pay by card", chat=cid)
    assert done.done == 'It\'s called "Pay by card" now.'
    assert world.codoh._chat(cid).data["title"] == "Pay by card"
    assert voice.act(world.codoh, "rename | ", chat=cid).said


def test_a_model_and_an_effort_are_the_chats_own(world, chat):
    """Before: "opus isn't active in this chat", when no plan with agents runs."""
    assert voice.act(world.codoh, "set | opus | high").said == ""
    assert chat.data["model"] == "opus" and chat.data["effort"] == "high"
