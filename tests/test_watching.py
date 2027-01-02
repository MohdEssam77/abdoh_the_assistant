"""Story 191: things Abdoh keeps an eye on (abdoh/watching.py, the router's ACTION watch_for,
the daemon's checks)."""

from test_gmail import FakeGmail, mail_router, said
from test_keep_listening import make_daemon

from abdoh.about import state_line
from abdoh.watching import MAX, Watching, every_seconds, run_check, verdict

HOUR = 3600


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def watching(tmp_path, answers, clock=None):
    """A Watching whose checks give `answers` in turn, run at once (no threads)."""
    told, asked = [], []

    def check(watch):
        asked.append(watch.what)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    found = Watching(tmp_path, check, lambda w, s: told.append((w.what, s)),
                     now=clock or Clock(), start=lambda fn: fn())  # fmt: skip
    return found, told, asked


def test_how_often():
    assert every_seconds("15m") == 900 and every_seconds("30 minutes") == 1800
    assert every_seconds("1h") == HOUR and every_seconds("2 hours") == 2 * HOUR
    assert every_seconds("daily") == 86400 and every_seconds("every day") == 86400
    assert every_seconds("1m") == 900  # never more often than every 15 minutes
    assert every_seconds("") == HOUR and every_seconds("whenever") == HOUR


def test_the_answer():
    assert verdict("YES\nAnna replied: Friday works.") == (True, "Anna replied: Friday works.")
    assert verdict("**No.**\nStill 549 euros.") == (False, "Still 549 euros.")
    assert verdict("Yes: it's 489 euros now.") == (True, "it's 489 euros now.")
    assert verdict("I'm not sure.")[0] is None and verdict("")[0] is None


def test_it_tells_once_then_stops(tmp_path):
    clock = Clock()
    found, told, asked = watching(tmp_path, ["NO\nStill 549.", "YES\nNow 489 euros."], clock)
    assert found.add("the RTX 5070 under 500 euros", "1h") == ""
    found.tick()
    assert asked == []  # the first look comes a minute after
    clock.now += 60
    found.tick()
    assert asked == ["the RTX 5070 under 500 euros"] and told == []
    assert found.items()[0]["last"] == "Still 549." and found.items()[0]["checks"] == 1
    clock.now += 60
    found.tick()  # not due yet: every hour
    assert len(asked) == 1
    clock.now += HOUR
    found.tick()
    assert told == [("the RTX 5070 under 500 euros", "Now 489 euros.")]
    assert found.items() == []  # stopped: told once
    clock.now += 2 * HOUR
    found.tick()
    assert len(asked) == 2


def test_a_failed_check_tries_again_next_time(tmp_path):
    clock = Clock()
    found, told, asked = watching(tmp_path, [RuntimeError("limit"), "YES\nDone."], clock)
    found.add("Anna's reply", "15m")
    clock.now += 60
    found.tick()
    assert found.items() and told == []
    clock.now += 900
    found.tick()
    assert told == [("Anna's reply", "Done.")]


def test_kept_across_a_restart_and_at_most_ten(tmp_path):
    found, _, _ = watching(tmp_path, [])
    found.add("Anna's reply", "daily")
    again, _, _ = watching(tmp_path, [])
    assert [w["what"] for w in again.items()] == ["Anna's reply"]
    assert again.items()[0]["every"] == "day"
    for i in range(MAX - 1):
        assert again.add(f"thing {i}") == ""
    assert "already" in again.add("one more")


def test_stop_by_words_or_all(tmp_path):
    found, _, _ = watching(tmp_path, [])
    found.add("the RTX 5070 price", "6h")
    found.add("Anna's reply", "1h")
    assert found.stop("the GPU") == "I couldn't tell which one to stop."
    assert "RTX 5070" in found.stop("the RTX price")
    assert [w["what"] for w in found.items()] == ["Anna's reply"]
    assert "Anna" in found.stop("all") and found.items() == []
    assert found.stop("all") == "I'm not keeping an eye on anything."
    found.add("x")
    found.remove(found.items()[0]["id"])
    assert found.items() == []


def test_the_ai_knows_what_is_watched(tmp_path):
    found, _, _ = watching(tmp_path, [])
    assert found.note() == ""
    found.add("Anna's reply", "1h")
    assert found.note() == "keeping an eye on: Anna's reply (every hour)"
    assert "keeping an eye on: Anna" in state_line(watching=found.note())


# ----- a check -----


def test_a_check_may_look_in_the_mail_and_nothing_else():
    asked, looked = [], []
    answers = [
        "ACTION mail: search | from:anna newer_than:2d\nACTION open_app: Spotify\n",
        "YES\nAnna replied: Friday works.",
    ]

    def ask(prompt):
        asked.append(prompt)
        return answers.pop(0)

    def lookup(kind, arg):
        looked.append((kind, arg))
        return "[emails]\nFrom: Anna. Friday works!"

    answer = run_check(ask, lookup, "Anna's reply about dinner", HOUR)
    assert verdict(answer) == (True, "Anna replied: Friday works.")
    assert looked == [("mail", "search | from:anna newer_than:2d")]  # Spotify isn't opened
    assert "Anna's reply about dinner" in asked[1] and "Friday works!" in asked[1]
    assert "every hour" in asked[0]


def test_a_check_never_changes_mail():
    looked = []
    answer = run_check(lambda p: "ACTION mail: send | a@b.c | Hi | text\nNO\nNothing yet.",
                       lambda k, a: looked.append(a) or "", "x", HOUR)  # fmt: skip
    assert looked == [] and verdict(answer) == (False, "Nothing yet.")


# ----- the router and the daemon -----


def test_the_ai_adds_and_stops_through_the_router(tmp_path):
    router, _, _, _ = mail_router(
        tmp_path,
        ["I'll keep an eye on it.\nACTION watch_for: Anna's reply | 1h\n"],
        ["Okay.\nACTION watch_for: stop | Anna\n"],
    )
    router.gmail = FakeGmail()
    seen = []
    router.on_watch_for = lambda arg: seen.append(arg) or ""
    assert said(router, "tell me when Anna replies") == "I'll keep an eye on it."
    said(router, "stop watching Anna")
    assert seen == ["Anna's reply | 1h", "stop | Anna"]


def test_the_daemon_adds_checks_and_tells(tmp_path, monkeypatch):
    daemon, bus = make_daemon(tmp_path)
    assert daemon._watch_for("the RTX 5070 under 500 euros | 6h") == ""
    assert daemon.watching.items()[0]["every"] == "6 hours"
    told = []
    monkeypatch.setattr(daemon, "say_later", lambda text, still=None, sound="": told.append(text))
    (watch,) = daemon.watching._items
    daemon._watch_turned_yes(watch, "It's 489 euros at Alternate now.")
    assert told == ["It's 489 euros at Alternate now."]
    assert ("history", "Abdoh: It's 489 euros at Alternate now.") in bus.pending_events()
    assert "Stopped watching" in daemon._watch_for("stop | RTX")
    daemon.handle_request("stop_watch_for", "nope")  # the window's Stop: nothing left to stop


def test_a_check_asks_apart_from_the_conversation(tmp_path):
    from contextlib import contextmanager

    daemon, _ = make_daemon(tmp_path)

    class Brain:
        apart_for = None

        @contextmanager
        def apart(self, seconds, *, raw=False):
            Brain.apart_for = (seconds, raw)
            yield

        def stream(self, prompt):
            yield "NO\n"
            yield "Not yet."

    daemon.router.brain = Brain()
    daemon.watching.add("Anna's reply", "1h")
    (watch,) = daemon.watching._items
    assert verdict(daemon._check_watch(watch)) == (False, "Not yet.")
    assert Brain.apart_for == (300, "seek")  # a check's short instructions, not everything


def test_at_most_two_checks_at_once(tmp_path):
    clock = Clock()
    started = []
    found = Watching(tmp_path, lambda w: "NO\nNot yet.", lambda w, s: None, now=clock,
                     start=started.append)  # fmt: skip
    for i in range(4):
        found.add(f"thing {i}", "1h")
    clock.now += 60
    found.tick()
    assert len(started) == 2  # still running (not run yet): the other two wait
    for run in started:
        run()
    found.tick()
    assert len(started) == 4


def test_news_that_comes_during_a_check_waits_for_the_next_one(tmp_path):
    seen = []

    def check(watch):
        seen.append(watch.news)
        if len(seen) == 1:
            w.nudge("Anna: I'm late", ["Anna"])  # while the AI thinks
        if len(seen) == 2:
            raise RuntimeError("no network")
        return "NO\nNothing yet."

    w = Watching(tmp_path, check, lambda *a: None, start=lambda fn: fn())
    w.add("a message from Anna")
    w.nudge("Anna: hi", ["Anna"])
    assert seen == ["Anna: hi"]
    w.tick()
    w.nudge("Anna: hello?", ["Anna"])  # the failed check's news is still there
    assert seen[1:] == ["Anna: I'm late", "Anna: I'm late\nAnna: hello?"]
