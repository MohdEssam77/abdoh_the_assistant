"""Work that goes on in the background while Abdoh listens (abdoh/jobs.py, the daemon, the
router, Claude Code; ABDOH_EPIC_14.md story 187)."""

import threading
import time

from test_daemon import StubRouter, make_daemon

from abdoh.config import Config
from abdoh.jobs import END, NOTHING, Jobs, Pump, short_title


def wait_for(condition, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


# ----- the list -----


def test_jobs_are_listed_found_and_stopped():
    clock = [1000.0]
    shown = []
    jobs = Jobs(on_change=shown.append, clock=lambda: clock[0])
    stopped = []
    ssd = jobs.add("the SSD analysis", stops=[lambda: stopped.append("ssd")])
    jobs.add("the price check of the RTX 5070", stops=[lambda: stopped.append("gpu")])
    clock[0] += 150
    jobs.step(ssd, "Running a command")
    assert jobs.note() == (
        "working in the background on the SSD analysis (2 minutes, now: running a command); "
        "the price check of the RTX 5070 (2 minutes)"
    )
    assert [j.title for j in jobs.find("the ssd")] == ["the SSD analysis"]
    assert [j.title for j in jobs.find("")] == ["the price check of the RTX 5070"]  # the latest
    assert jobs.find("the weather") == []
    assert [j.title for j in jobs.stop("ssd analysis")] == ["the SSD analysis"]
    assert stopped == ["ssd"] and ssd.status == "stopped"
    assert [j["status"] for j in jobs.items()] == ["stopped", "running"]
    jobs.stop("all")
    assert stopped == ["ssd", "gpu"] and jobs.note() == ""
    clock[0] += 61  # finished ones leave the list after a while
    assert jobs.items() == []


def test_titles_are_short():
    assert short_title("  check   what fills my SSD. ") == "check what fills my SSD"
    long = short_title("word " * 40)
    assert len(long) <= 80 and long.endswith("…")


# ----- reading a reply in its own thread -----


def test_the_pump_reads_one_sentence_each_time_its_asked():
    read = []

    def reply():
        for word in ("one", "two", "three"):
            read.append(word)
            yield word

    pump = Pump(reply())
    pump.ask()
    assert pump.get(1) == "one"
    time.sleep(0.05)
    assert read == ["one"]  # nothing is read ahead: actions keep their order
    pump.ask()
    assert pump.get(1) == "two"
    pump.close(wait=1)
    assert pump.done() and read == ["one", "two"]


def test_the_pump_says_when_the_reply_ends_or_fails():
    pump = Pump(iter(["only"]))
    pump.ask()
    assert pump.get(1) == "only"
    pump.ask()
    assert pump.get(1) is END

    def broken():
        yield "first"
        raise ValueError("boom")

    pump = Pump(broken())
    pump.ask()
    pump.get(1)
    pump.ask()
    assert isinstance(pump.get(1), ValueError)


def test_waiting_on_the_pump_can_time_out():
    gate = threading.Event()

    def slow():
        gate.wait(5)
        yield "late"

    pump = Pump(slow())
    pump.ask()
    assert pump.get(0.05) is NOTHING
    gate.set()
    assert pump.get(1) == "late"


# ----- the daemon: a slow reply goes on in the background -----


class SlowRouter(StubRouter):
    """Its first reply says a sentence, then works until `gate` opens; others are quick."""

    def __init__(self, gate, ask_for_it=False, ending="Docker uses 91 GB."):
        super().__init__([])
        self.gate = gate
        self.ask_for_it = ask_for_it
        self.ending = ending  # what it says at the end ("": nothing)
        self.done = []
        self.stopped = threading.Event()

    def handle(self, text, aside=False, woken=False):
        self.requests.append(text)
        if len(self.requests) > 1:
            return iter(["It's noon."])
        return self._slow()

    def _slow(self):
        yield "Let me check your drive."
        if self.ask_for_it:
            self.on_background("the SSD analysis")
        self.gate.wait(5)
        if self.ending:
            yield self.ending

    def detached(self):
        return self.stopped.set

    def background_done(self, title, answer, board=""):
        self.done.append((title, answer))


def slow_daemon(ask_for_it=False, after=0.2, ending="Docker uses 91 GB."):
    gate = threading.Event()
    router = SlowRouter(gate, ask_for_it, ending)
    cfg = Config()
    cfg.claude.background_after_seconds = after
    daemon = make_daemon(router, cfg=cfg)
    later = []
    daemon.say_later = lambda text, still=None, sound="": later.append((text, sound))
    return daemon, router, gate, later


def test_a_reply_that_takes_long_goes_on_in_the_background():
    daemon, router, gate, later = slow_daemon()
    started = time.monotonic()
    reply = daemon.handle_text("check what fills my SSD")
    assert time.monotonic() - started < 3  # Abdoh didn't wait for it
    assert reply == ("Let me check your drive. This takes a while, so I'll keep working on it "
                     "and tell you when it's done.")  # fmt: skip
    [job] = daemon.jobs.items()
    assert job["status"] == "running" and job["title"] == "check what fills my SSD"
    assert "working in the background on check what fills my SSD" in daemon._state_line()
    assert daemon.handle_text("what time is it") == "It's noon."  # Abdoh listens meanwhile
    gate.set()
    assert wait_for(lambda: later)
    assert later == [("Done with what you asked: check what fills my SSD. Docker uses 91 GB.",
                      "notice")]  # fmt: skip
    assert router.done == [("check what fills my SSD", "Docker uses 91 GB.")]
    assert daemon.jobs.items()[0]["status"] == "done"


def test_the_ai_can_ask_for_the_background_up_front():
    daemon, router, gate, later = slow_daemon(ask_for_it=True, after=0)  # never by itself
    reply = daemon.handle_text("analyse my SSD")
    assert reply == "Let me check your drive."  # it said it's on it: nothing added
    assert daemon.jobs.items()[0]["title"] == "the SSD analysis"
    gate.set()
    assert wait_for(lambda: later)
    assert later[0][0] == "Done with the SSD analysis. Docker uses 91 GB."


def test_what_was_read_ahead_goes_along_to_the_background():
    from abdoh.speech.tts import FakeSpeaker

    class Voice(FakeSpeaker):  # makes the next sentence's sound while it says one
        def prepare(self, text):
            return ([0.0], text)

        def play_prepared(self, prepared):
            self.say(prepared[1])

        def say(self, text):
            time.sleep(0.2)
            super().say(text)

    for rest in ([], ["The rest is fine."]):
        daemon, router, gate, later = slow_daemon()
        daemon.speaker = Voice()

        def reply(rest=rest, daemon=daemon):
            yield "Let me look."
            daemon._background_asked("the SSD analysis")  # ACTION background
            yield "Docker uses 91 GB."  # there before "Let me look." is said
            yield from rest

        daemon._speak_stream(reply(), time.perf_counter())
        assert daemon.speaker.said == ["Let me look."]
        assert wait_for(lambda later=later: later)
        answer = " ".join(["Docker uses 91 GB.", *rest])
        assert later[0][0] == f"Done with the SSD analysis. {answer}"
        assert daemon.jobs.items()[0]["status"] == "done"


def test_background_work_the_ai_couldnt_answer_isnt_done():
    from abdoh.system_skills import Failed

    broke = "The connection to OpenRouter broke off. Try again."
    daemon, router, gate, later = slow_daemon(ending=Failed(broke))
    daemon.handle_text("check my mail")
    gate.set()
    assert wait_for(lambda: later)
    assert later[0][0] == f"I couldn't finish what you asked: check my mail. {broke}"
    assert daemon.jobs.items()[0]["status"] == "failed"

    daemon, router, gate, later = slow_daemon(ending="")  # an empty answer
    daemon.handle_text("check my mail")
    gate.set()
    assert wait_for(lambda: later)
    assert later[0][0] == ("I couldn't finish what you asked: check my mail: the AI gave no "
                           "answer. Try again, or pick another model in Settings, AI.")  # fmt: skip


def test_no_takes_a_while_when_its_already_done():
    daemon, router, gate, later = slow_daemon()
    gate.set()  # it's done the moment it goes to the background
    spoken = []
    job = type("J", (), {"status": "done"})()
    daemon.jobs.add = lambda *a, **k: job
    daemon._speak = spoken.append
    daemon._finish_in_background = lambda job, pump: None
    assert daemon._detach(type("P", (), {"close": lambda self: None})(), []) is True
    assert spoken == []


def test_work_that_ended_can_be_removed_from_the_list():
    from abdoh.jobs import Jobs

    shown = []
    jobs = Jobs(on_change=shown.append)
    running, ended = jobs.add("check my SSD"), jobs.add("check my mail")
    jobs.finish(ended, "failed")
    assert jobs.remove(running.id) is False  # running: stop it first
    assert jobs.remove(ended.id) is True and jobs.remove("nope") is False
    assert [j["title"] for j in jobs.items()] == ["check my SSD"]
    assert [j["title"] for j in shown[-1]] == ["check my SSD"]  # the window was told


def test_work_that_ended_leaves_the_list_by_itself_after_a_minute():
    shown, waiting = [], []
    jobs = Jobs(on_change=shown.append, later=lambda seconds, do: waiting.append((seconds, do)))
    running, ended = jobs.add("check my SSD"), jobs.add("check my mail")
    jobs.finish(ended)
    assert [j["title"] for j in shown[-1]] == ["check my SSD", "check my mail"]
    [(seconds, leave)] = waiting  # only the one that ended; the other goes on
    assert seconds == 60
    leave()
    assert [j["title"] for j in shown[-1]] == ["check my SSD"]  # nobody pressed the ×
    told = len(shown)
    jobs.finish(running, "failed")
    jobs.remove(running.id)  # the × came first
    waiting[1][1]()
    assert shown[-1] == [] and len(shown) == told + 2


def test_the_minute_is_kept_by_a_clock_of_its_own(monkeypatch):
    monkeypatch.setattr("abdoh.jobs.KEEP_DONE_SECONDS", 0.05)
    shown = []
    gone = threading.Event()
    jobs = Jobs(on_change=lambda items: (shown.append(items), items or gone.set()))
    jobs.finish(jobs.add("check my mail"))
    assert gone.wait(5) and shown[-1] == []


def test_stopping_background_work():
    daemon, router, gate, later = slow_daemon()
    daemon.handle_text("check what fills my SSD")
    assert daemon.stop_jobs("the ssd") == "Stopped check what fills my SSD."
    assert router.stopped.is_set()  # the agent's task was told to stop
    gate.set()
    time.sleep(0.2)
    assert later == []  # a stopped job says nothing more
    assert daemon.stop_jobs("the ssd") == "There's nothing like that going on in the background."


def test_without_the_background_setting_the_reply_is_waited_for():
    daemon, router, gate, later = slow_daemon(after=0)
    threading.Timer(0.3, gate.set).start()
    assert daemon.handle_text("check what fills my SSD") == (
        "Let me check your drive. Docker uses 91 GB.")  # fmt: skip
    assert daemon.jobs.items() == []


def test_stopping_the_reply_still_stops_it_at_once():
    daemon, router, gate, later = slow_daemon(after=0)
    threading.Timer(0.2, daemon.stop_speaking).start()
    started = time.monotonic()
    daemon.handle_text("check what fills my SSD")
    gate.set()
    assert time.monotonic() - started < 3 and daemon.jobs.items() == []
