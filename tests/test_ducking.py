"""Other apps go quieter while Abdoh listens (a fake volume mixer)."""

from dataclasses import replace

from abdoh.audio.ducking import Ducker, abdohs_ducker
from abdoh.winaudio import AppSession

OWN = 100


class Mixer:
    def __init__(self, *sessions):
        self.sessions = {s.id: s for s in sessions}
        self.changes = []

    def list(self):
        return list(self.sessions.values())

    def set(self, session_id, percent):
        self.changes.append((session_id, percent))
        if session_id not in self.sessions:
            return False
        self.sessions[session_id] = replace(self.sessions[session_id], volume=percent)
        return True

    def volume(self, session_id):
        return self.sessions[session_id].volume


def app(sid, program, volume=100, playing=True, pid=1, muted=False):
    return AppSession(sid, pid, program, "", volume, muted, playing)


def make(*sessions):
    mixer = Mixer(*sessions)
    return Ducker(mixer.list, mixer.set, own_pid=OWN), mixer


def test_playing_apps_go_down_and_come_back():
    ducker, mixer = make(app("b", "brave", 100), app("s", "spotify", 60, pid=2))
    assert ducker.duck(30) == 2
    assert (mixer.volume("b"), mixer.volume("s")) == (30, 18)
    ducker.release()
    assert (mixer.volume("b"), mixer.volume("s")) == (100, 60)


def test_abdoh_itself_and_quiet_apps_are_left_alone():
    ducker, mixer = make(
        app("me", "Abdoh", pid=OWN),  # Abdoh's own voice
        app("idle", "discord", playing=False),
        app("muted", "spotify", muted=True),
        app("zero", "chrome", volume=0),
    )
    assert ducker.duck(30) == 0
    assert mixer.changes == []


def test_ducking_twice_does_nothing_more():
    ducker, mixer = make(app("b", "brave", 100))
    ducker.duck(30)
    ducker.duck(30)
    assert mixer.volume("b") == 30
    ducker.release()
    ducker.release()
    assert mixer.volume("b") == 100 and len(mixer.changes) == 2


def test_an_app_you_changed_meanwhile_keeps_your_volume():
    ducker, mixer = make(app("b", "brave", 100), app("s", "spotify", 80, pid=2))
    ducker.duck(30)
    mixer.set("s", 50)  # you turned Spotify up yourself
    ducker.release()
    assert (mixer.volume("b"), mixer.volume("s")) == (100, 50)


def test_an_app_that_closed_meanwhile_is_skipped():
    ducker, mixer = make(app("b", "brave", 100))
    ducker.duck(30)
    del mixer.sessions["b"]
    ducker.release()  # no error
    assert not ducker.ducked


def test_a_quiet_app_never_goes_to_zero():
    ducker, mixer = make(app("b", "brave", 2))
    ducker.duck(30)
    assert mixer.volume("b") == 1


# ----- when Abdoh does it -----


class FakeDucker:
    """Writes what happened into `order`, next to what was said."""

    def __init__(self, order):
        self.order = order

    def duck(self, percent):
        self.order.append(("duck", percent))

    def release(self):
        self.order.append(("release",))


class Router:
    brain = None
    registry = None

    def __init__(self, *replies):
        self.replies = list(replies)

    def add_builtin(self, name, triggers, handler):
        pass

    def builtin_name(self, text):
        return None

    def handle(self, text, aside=False, woken=False):
        return self.replies.pop(0) if self.replies else "Okay."


def daemon_with(router, texts, cfg=None):
    from fakes import FakeMic, FakeTranscriber, FakeWakeWord, silent_block, tone_block

    from abdoh.config import Config
    from abdoh.daemon import Daemon
    from abdoh.speech.tts import FakeSpeaker

    mic = FakeMic([tone_block()] * 2 + [tone_block()] * 3 + [silent_block()] * 12)  # wake, request
    order = []
    daemon = Daemon(
        cfg or Config(follow_up_seconds=0),
        router,
        FakeSpeaker(),
        lambda: mic,
        FakeWakeWord(fire_on=2),
        FakeTranscriber(texts),
        ducker=FakeDucker(order),
    )
    original = daemon.speaker.say
    daemon.speaker.say = lambda text: (order.append(("say", text)), original(text))
    return daemon, mic, order


def test_other_apps_are_quiet_from_the_wake_word_until_the_answer_is_said():
    daemon, mic, order = daemon_with(Router("It's noon."), ["Abdoh what time is it"])
    daemon._listen_once(mic)
    # Ducked on the wake word, when recording starts and when speaking (the real Ducker ignores
    # the repeats).
    assert order == [("duck", 30)] * 3 + [("say", "It's noon."), ("release",)]


def test_they_stay_quiet_while_abdoh_listens_for_more():
    from abdoh.config import Config

    daemon, mic, order = daemon_with(Router(["Which city?"]), ["Abdoh weather"], Config())
    daemon._listen_once(mic)  # Claude asked a question: Abdoh listens for the answer next
    assert daemon._awaiting_answer and ("release",) not in order
    daemon._listen_once(mic)  # nothing was said: done
    assert order[-1] == ("release",)


def test_turned_off_nothing_changes():
    from abdoh.config import Config

    daemon, mic, order = daemon_with(
        Router("It's noon."), ["Abdoh time"], Config(follow_up_seconds=0, duck_others=False)
    )
    daemon._listen_once(mic)
    assert ("duck", 30) not in order


def test_the_share_comes_from_the_settings():
    from abdoh.config import Config

    daemon, mic, order = daemon_with(
        Router("Okay."), ["Abdoh hi"], Config(follow_up_seconds=0, duck_percent=10)
    )
    daemon._listen_once(mic)
    assert order[0] == ("duck", 10)


def test_quitting_gives_the_volume_back():
    daemon, _, order = daemon_with(Router(), [])
    daemon.stop()
    assert order == [("release",)]


# ----- for the whole conversation -----


def test_an_app_that_starts_playing_later_goes_down_too():
    later = app("b", "spotify.exe", 80, playing=False, pid=2)
    mixer = Mixer(app("a", "chrome.exe", 100), later)
    ducker = Ducker(mixer.list, mixer.set, own_pid=OWN, follow_seconds=None)
    assert ducker.duck(30) == 1
    assert ducker.refresh() == 0  # nothing new yet
    mixer.sessions["b"] = replace(later, playing=True)  # the next song starts
    assert ducker.refresh() == 1
    assert (mixer.volume("a"), mixer.volume("b")) == (30, 24)
    assert ducker.refresh() == 0  # once is enough
    ducker.release()
    assert (mixer.volume("a"), mixer.volume("b")) == (100, 80)


def test_nothing_is_lowered_after_the_conversation():
    mixer = Mixer(app("a", "chrome.exe", 100, playing=False))
    ducker = Ducker(mixer.list, mixer.set, own_pid=OWN, follow_seconds=None)
    ducker.duck(30)
    ducker.release()
    mixer.sessions["a"] = replace(mixer.sessions["a"], playing=True)
    assert ducker.refresh() == 0 and mixer.volume("a") == 100


def test_the_mixer_is_followed_in_the_background():
    import time

    later = app("b", "spotify.exe", 80, playing=False, pid=2)
    mixer = Mixer(later)
    ducker = Ducker(mixer.list, mixer.set, own_pid=OWN, follow_seconds=0.01)
    ducker.duck(50)
    mixer.sessions["b"] = replace(later, playing=True)
    for _ in range(200):
        if mixer.volume("b") == 40:
            break
        time.sleep(0.01)
    ducker.release()
    assert mixer.volume("b") == 80 and ("b", 40) in mixer.changes


def test_a_typed_requests_spoken_reply_lowers_the_others_and_gives_them_back():
    daemon, _, order = daemon_with(Router("It's noon."), [])
    daemon.handle_text("what time is it")
    assert order == [("duck", 30), ("say", "It's noon."), ("release",)]


def test_a_quiet_action_doesnt_touch_the_others():
    from abdoh.system_skills import Done

    daemon, _, order = daemon_with(Router(Done("Opening Spotify.")), [])
    daemon.handle_text("open spotify")
    assert ("duck", 30) not in order


def test_the_log_names_only_the_apps_making_sound(caplog):
    """It listed a dozen silent, nameless sessions every time (the owner's log)."""
    ducker, _ = make(
        app("b", "brave", 100),
        *(app(f"x{i}", "", playing=False) for i in range(8)),
        app("w", "msedgewebview2", playing=False),
    )
    with caplog.at_level("INFO"):
        ducker.duck(30)
    line = next(r.getMessage() for r in caplog.records if "for the conversation" in r.getMessage())
    assert line == "Lowered 1 app(s) for the conversation; brave: 100%"


# ----- Story 216: pause media vs duck vs nothing, and separate live-call option -----


def test_pause_media_pauses_playing_player_and_resumes():
    toggles = []
    mixer = Mixer(app("s", "spotify", 80, pid=2))
    ducker = Ducker(
        mixer.list,
        mixer.set,
        own_pid=OWN,
        follow_seconds=None,
        capture_pids=lambda: set(),
        toggle_media=lambda: toggles.append("toggle"),
        sounding=lambda: {s.id for s in mixer.list() if s.playing},
    )
    assert ducker.duck(30, media_action="pause", call_action="duck") == 1
    assert toggles == ["toggle"]
    assert mixer.volume("s") == 80  # paused, not volume-lowered
    ducker.release(resume_media=True)
    assert toggles == ["toggle", "toggle"]


def test_pause_media_does_not_toggle_when_nothing_is_playing():
    toggles = []
    mixer = Mixer(app("s", "spotify", 80, playing=False, pid=2))
    ducker = Ducker(
        mixer.list,
        mixer.set,
        own_pid=OWN,
        follow_seconds=None,
        capture_pids=lambda: set(),
        toggle_media=lambda: toggles.append("toggle"),
        sounding=lambda: {s.id for s in mixer.list() if s.playing},
    )
    assert ducker.duck(30, media_action="pause", call_action="duck") == 0
    assert toggles == []
    ducker.release()
    assert toggles == []


def test_a_paused_player_windows_still_calls_active_is_not_pressed():
    """Brave stays "active" after you pause it: Play/Pause would start it again."""
    toggles = []
    mixer = Mixer(app("b", "brave", 100, pid=2))
    ducker = Ducker(
        mixer.list,
        mixer.set,
        own_pid=OWN,
        follow_seconds=None,
        capture_pids=lambda: set(),
        toggle_media=lambda: toggles.append("toggle"),
        sounding=lambda: set(),  # silent
    )
    assert ducker.duck(30, media_action="pause", call_action="duck") == 0
    ducker.release()
    assert toggles == []


def test_pause_media_stays_paused_when_user_controlled_media():
    toggles = []
    mixer = Mixer(app("s", "spotify", 80, pid=2))
    ducker = Ducker(
        mixer.list,
        mixer.set,
        own_pid=OWN,
        follow_seconds=None,
        capture_pids=lambda: set(),
        toggle_media=lambda: toggles.append("toggle"),
        sounding=lambda: {s.id for s in mixer.list() if s.playing},
    )
    ducker.duck(30, media_action="pause", call_action="duck")
    ducker.release(resume_media=False)
    assert toggles == ["toggle"]  # did not resume what the user asked to pause


def test_live_calls_are_never_paused_and_use_call_action():
    toggles = []
    # Browser on a Google Meet call (active mic capture pid=5) + Zoom app (pid=6)
    mixer = Mixer(app("meet", "chrome", 100, pid=5), app("z", "zoom", 90, pid=6))
    ducker = Ducker(
        mixer.list,
        mixer.set,
        own_pid=OWN,
        follow_seconds=None,
        capture_pids=lambda: {5},
        toggle_media=lambda: toggles.append("toggle"),
        sounding=lambda: {s.id for s in mixer.list() if s.playing},
    )
    # call_action="duck": ducks calls, never pauses them
    assert ducker.duck(30, media_action="pause", call_action="duck") == 2
    assert toggles == []
    assert (mixer.volume("meet"), mixer.volume("z")) == (30, 27)
    ducker.release()
    assert (mixer.volume("meet"), mixer.volume("z")) == (100, 90)

    # call_action="nothing": leaves live calls untouched
    assert ducker.duck(30, media_action="pause", call_action="nothing") == 0
    assert toggles == []
    assert (mixer.volume("meet"), mixer.volume("z")) == (100, 90)
    ducker.release()


def test_mixed_media_and_call_handles_each_independently():
    toggles = []
    mixer = Mixer(app("sp", "spotify", 80, pid=2), app("tm", "teams", 100, pid=3))
    ducker = Ducker(
        mixer.list,
        mixer.set,
        own_pid=OWN,
        follow_seconds=None,
        capture_pids=lambda: set(),
        toggle_media=lambda: toggles.append("toggle"),
        sounding=lambda: {s.id for s in mixer.list() if s.playing},
    )
    ducker.duck(25, media_action="pause", call_action="duck")
    assert toggles == ["toggle"]  # Spotify paused
    assert mixer.volume("sp") == 80
    assert mixer.volume("tm") == 25  # Teams ducked
    ducker.release()
    assert toggles == ["toggle", "toggle"]
    assert mixer.volume("tm") == 100


def test_wake_media_and_call_settings_roundtrip(tmp_path):
    from abdoh.config import load_config
    from abdoh.settings import save_settings

    saved = save_settings(tmp_path, {"wake_media_action": "nothing", "wake_call_action": "nothing"})
    assert saved.wake_media_action == "nothing"
    assert saved.wake_call_action == "nothing"
    assert saved.duck_others is False
    saved2 = save_settings(tmp_path, {"wake_media_action": "pause"})
    assert saved2.duck_others is True
    assert load_config(tmp_path).wake_media_action == "pause"


def test_play_pause_asked_while_paused_for_the_conversation_keeps_it_paused():
    """ "Stop the music" after the wake word paused it: pressing would start it again."""
    from abdoh.computer import Computer

    toggles = []
    mixer = Mixer(app("b", "brave", 100, pid=2))
    ducker = Ducker(mixer.list, mixer.set, own_pid=OWN, follow_seconds=None,
                    capture_pids=lambda: set(), toggle_media=lambda: toggles.append("toggle"),
                    sounding=lambda: {"b"})  # fmt: skip
    pressed = []
    computer = Computer(press_key=pressed.append)
    computer.paused_for_talk = ducker.keep_paused
    ducker.duck(30, media_action="pause", call_action="duck")
    computer.media("play_pause")
    computer.media("volume_up")
    ducker.release(resume_media=True)
    assert toggles == ["toggle"]  # paused once, never started again
    assert pressed == ["volume_up"]
    computer.media("play_pause")  # nothing paused now: pressed as asked
    assert pressed == ["volume_up", "play_pause"]


def paused_player(**options):
    """A playing Spotify, paused for a notice: (its ducker, the presses, what makes sound)."""
    presses, loud = [], {"s"}
    ducker = Ducker(lambda: [app("s", "spotify"), app("a", "Abdoh", pid=2)], lambda *a: True,
                    own_pid=OWN, toggle_media=lambda: presses.append(1), sounding=lambda: loud,
                    **options)  # fmt: skip
    ducker.duck(30, media_action="pause")
    return ducker, presses, loud


def test_music_you_started_again_isnt_stopped_by_the_resume():
    ducker, presses, loud = paused_player(look_first=True)
    ducker.release()  # it still sounds: you pressed play during the notice
    assert presses == [1]
    ducker, presses, loud = paused_player(look_first=True)
    loud.clear()  # paused, as it was left
    ducker.release()
    assert presses == [1, 1]


def test_the_other_app_is_left_alone():
    mixer = Mixer(app("a", "Abdoh.exe"), app("b", "brave", pid=2))
    ducker = Ducker(mixer.list, mixer.set, own_pid=OWN, leave=frozenset({"abdoh"}))
    assert ducker.duck(30) == 1
    assert (mixer.volume("a"), mixer.volume("b")) == (100, 30)
    presses = []
    ducker = Ducker(lambda: [app("a", "abdoh")], own_pid=OWN, leave=frozenset({"abdoh"}),
                    toggle_media=lambda: presses.append(1), sounding=lambda: {"a"})  # fmt: skip
    ducker.duck(30, media_action="pause")
    ducker.release()
    assert presses == []  # only Abdoh was talking: Play/Pause would have started the music


def test_codohs_own_voice_isnt_lowered_while_it_talks():
    """Codoh asks for quiet, then starts to talk: with the microphone open it looked like a call."""
    mixer = Mixer(app("music", "brave", pid=2), app("meeting", "zoom", pid=3))
    ducker = abdohs_ducker(
        sessions=mixer.list, set_volume=mixer.set, own_pid=OWN, follow_seconds=None,
        capture_pids=lambda: {7}, toggle_media=lambda: None, sounding=lambda: {"music"},
    )  # fmt: skip
    ducker.duck(25, media_action="pause", call_action="duck")
    mixer.sessions["codoh"] = app("codoh", "Codoh", pid=7)
    assert ducker.refresh() == 0
    ducker.release()
    assert (mixer.volume("codoh"), mixer.volume("meeting")) == (100, 100)
    assert all(changed != "codoh" for changed, _ in mixer.changes)
