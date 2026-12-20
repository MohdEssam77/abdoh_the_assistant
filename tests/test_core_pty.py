"""A program gets a real (hidden) terminal, and what it prints comes back as plain text."""

import sys
import threading
import time

import pytest

from abdoh_core.pty import TerminalError, plain, run_in_terminal

TTY = "import sys; print('tty', sys.stdin.isatty(), sys.stdout.isatty())"


def test_the_program_sees_a_terminal(tmp_path):
    assert "tty True True" in run_in_terminal([sys.executable, "-c", TTY], tmp_path, seconds=20)


def test_it_runs_in_the_folder_with_the_words_as_they_are(tmp_path):
    code = "import os, sys; print(os.path.basename(os.getcwd()), len(sys.argv[1]), sys.argv[1][:9])"
    words = 'two "words"\nand a second line'
    got = run_in_terminal([sys.executable, "-c", code, words], tmp_path, seconds=20)
    assert f"{tmp_path.name} {len(words)} two" in got


def test_it_ends_when_it_has_enough_is_stopped_or_takes_too_long(tmp_path):
    slow = [sys.executable, "-u", "-c", "import time; print('ready'); time.sleep(60)"]
    before = time.monotonic()
    assert "ready" in run_in_terminal(slow, tmp_path, seconds=30, enough=lambda t: "ready" in t)
    stop = threading.Event()
    stop.set()
    run_in_terminal(slow, tmp_path, seconds=30, stop=stop)
    run_in_terminal(slow, tmp_path, seconds=0.5)
    assert time.monotonic() - before < 25


def test_a_program_that_isnt_there(tmp_path):
    with pytest.raises(TerminalError):
        run_in_terminal([str(tmp_path / "nothing.exe")], tmp_path)


def test_plain_drops_colours_titles_and_returns():
    assert plain("\x1b[1;32mhi\x1b[0m\r\n\x1b]0;title\x07there\x1b[2K") == "hi\nthere"
    assert plain("run\x1b[1Cit\x1b[3Cnow\x1b[5;1Hnext") == "run it   now\nnext"
