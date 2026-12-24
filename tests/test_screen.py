"""What a terminal program shows, read from its output (abdoh_core/screen.py)."""

import sys

import pytest

from abdoh_core.pty import run_in_terminal
from abdoh_core.screen import Screen


def drawn(*parts: str, columns=20, rows=4) -> Screen:
    screen = Screen(columns, rows)
    for part in parts:
        screen.feed(part.encode())
    return screen


def test_a_line_drawn_over_shows_only_its_last_words():
    assert drawn("one\r\ntwo\x1b[1;1Hnew").lines() == ["new", "two", "", ""]
    assert drawn("working 1\rworking 2\x1b[K").lines()[0] == "working 2"
    assert drawn("a long line\r\x1b[Kshort").lines()[0] == "short"
    assert drawn("old\r\nold\x1b[2J\x1b[Hnew").text().split() == ["new"]


def test_the_cursor_moves_and_lines_scroll():
    assert drawn("a\r\nb\r\nc\r\nd\r\ne").lines() == ["b", "c", "d", "e"]
    assert drawn("a\r\nb\r\nc\x1b[2A\x1b[3Gx\x1b[Bz").lines() == ["a x", "b  z", "c", ""]
    assert drawn("abcdef\x1b[4D\x1b[2P").lines()[0] == "abef"
    assert drawn("abcd\x1b[3D\x1b[2@xy").lines()[0] == "axybcd"
    assert drawn("a\r\nb\r\nc\x1b[2;1H\x1b[L").lines() == ["a", "", "b", "c"]
    assert drawn("a\r\nb\r\nc\x1b[2;1H\x1b[M").lines() == ["a", "c", "", ""]
    assert drawn("x" * 25).lines()[:2] == ["x" * 20, "x" * 5]
    assert drawn("a\x1b7\x1b[3;3Hb\x1b8c").lines()[0] == "ac"


def test_colours_wide_letters_and_what_comes_in_pieces():
    assert drawn("\x1b[1;31mred\x1b[0m").lines()[0] == "red"
    assert drawn("漢字a").lines()[0] == "漢字a"
    screen = Screen(20, 2)
    for byte in "é\x1b[31mü\x1b]0;My title\x07 end".encode():
        screen.feed(bytes([byte]))
    assert screen.lines()[0] == "éü end" and screen.title == "My title"


def test_what_it_tells_the_terminal_is_kept():
    screen = drawn("\x1b]7501;state=working\x1b\\a\x1b]7501;state=done\x07b", "\x1b]8;;x\x07")
    assert screen.told["7501"] == "state=done" and screen.lines()[0] == "ab"


def test_nothing_odd_breaks_it():
    screen = drawn(
        "\x1b[999;999Hx", "\x1b[0;0H\x1b[99S", "\x1b[99L\x1b[99M\x1b[99X\x1b[99P", "\x1b[99@"
    )
    screen.feed(b"\xff\xfe\x1b[?25l\x1b(B\x1b[>4;2m" + b"\x1b]" + b"y" * 5000 + b"\x07ok")
    assert len(screen.lines()) == 4 and all(len(line) <= 20 for line in screen.lines())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own terminal")
def test_a_real_terminal_has_the_screens_size(tmp_path):
    screen = Screen(90, 30)
    code = "import os; s = os.get_terminal_size(); print(s.columns, s.lines)"
    run_in_terminal([sys.executable, "-c", code], tmp_path, seconds=20, screen=screen)
    assert "90 30" in screen.text()
