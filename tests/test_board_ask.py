"""A board that stays only grows: the AI is told what's on it, and can empty it."""

from test_daemon import StubRouter, make_daemon

from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.router import Router


class Brain:
    def __init__(self, reply: str):
        self.reply, self.prompts = reply, []

    def stream(self, prompt, image=None):
        self.prompts.append(prompt)
        yield self.reply


def make_router(tmp_path, titles: list[str], reply: str):
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.on_board = lambda card, text: None
    router.board_titles = lambda: titles
    cleared = []
    router.on_board_clear = lambda: cleared.append(True)
    router.brain = Brain(reply)
    return router, cleared


def test_the_ai_is_told_whats_on_the_board_and_can_clear_it(tmp_path):
    router, cleared = make_router(tmp_path, ["Merge sort"], "ACTION board: clear\n")
    " ".join(router.handle("explain quicksort there"))
    assert '"Merge sort"' in router.brain.prompts[0] and cleared == [True]


def test_an_empty_board_needs_no_note(tmp_path):
    router, cleared = make_router(tmp_path, [], "ACTION board: clear\n")
    " ".join(router.handle("explain quicksort there"))
    assert "The board already has" not in router.brain.prompts[0] and cleared == []


def test_only_the_board_that_stays_is_listed_and_emptied():
    daemon = make_daemon(StubRouter({}))
    daemon._pause = lambda seconds: None
    daemon._phone_turn = True
    daemon._on_board(1, "## Merge sort\ntext")
    assert daemon._board_titles() == ["Merge sort"]
    daemon._phone_turn = False
    assert daemon._board_titles() == []  # the chat: each answer has its own
    daemon._phone_turn = True
    daemon._turn_board = {}
    daemon._clear_board()
    assert daemon._board_titles() == []
