from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_computer import FakeTimer

from abdoh.commands.actions import ActionError
from abdoh.commands.matcher import normalize
from abdoh.computer import Computer, Timers
from abdoh.desk import Reminders
from abdoh.local_skills import HELP, LocalSkills, parse_reminder, spoken_number

NOW = datetime(2026, 11, 16, 14, 0)  # a Monday afternoon


class FakeApps:
    def __init__(self, known=("Calculator",)):
        self.known = {k.lower(): k for k in known}

    def find(self, spoken):
        return self.known.get(spoken.replace("the ", ""))


class FakeTimers:
    def __init__(self):
        self.cancelled = 0

    def cancel_all(self):
        self.cancelled += 1
        return "Timer cancelled."


class FakeNotes:
    def __init__(self):
        self.lines = []

    def add(self, text):
        self.lines.append(text)

    def recent(self, count=5):
        return self.lines[-count:]


class FakeReminders:
    def __init__(self):
        self.items = []

    def add(self, when, text):
        self.items.append((when, text))

    def pending(self):
        return sorted(self.items)

    def cancel_all(self):
        count, self.items = len(self.items), []
        return count


class FakeComputer:
    def __init__(self):
        self.calls = []
        self.apps = FakeApps()
        self.timers = FakeTimers()
        self.notes = FakeNotes()
        self.reminders = FakeReminders()
        self.level = 40  # volume
        self.light = 50  # brightness
        self.power = (79, True)

    def now(self):
        return NOW

    def volume(self):
        return self.level

    def set_volume(self, percent):
        self.level = percent
        self.calls.append(("volume", percent))
        return percent

    def set_muted(self, muted):
        self.calls.append(("muted", muted))

    def brightness(self):
        return self.light

    def set_brightness(self, percent):
        self.light = percent
        self.calls.append(("brightness", percent))
        return percent

    def battery(self):
        return self.power

    def type_text(self, text):
        self.calls.append(("type", text))

    def window(self, action):
        self.calls.append(("window", action))

    def screenshot(self):
        self.calls.append(("screenshot",))
        return Path("C:/Users/me/Pictures/Screenshots/Abdoh 2026-11-16 14.00.00.png")

    def open_notes(self):
        self.calls.append(("open_notes",))

    def media(self, key):
        self.calls.append(("media", key))

    def lock(self):
        self.calls.append(("lock",))

    def timer(self, text):
        self.calls.append(("timer", text))
        return "Okay, 5 minute timer starting now."

    def open_app(self, name):
        self.calls.append(("open", name))
        return self.apps.find(name)


@pytest.fixture
def skills():
    return LocalSkills(FakeComputer())


@pytest.mark.parametrize(
    "request_text, key",
    [
        ("volume up", "volume_up"),
        ("turn the volume up", "volume_up"),
        ("can you turn it down", "volume_down"),
        ("pause", "play_pause"),
        ("pause the music", "play_pause"),
        ("resume the song please", "play_pause"),
        ("stop the music", "play_pause"),
        ("next song", "next"),
        ("skip this song", "next"),
        ("previous track", "previous"),
        ("go back a song", "previous"),
    ],
)
def test_media_keys(skills, request_text, key):
    assert skills.handle(request_text) == ""  # done quietly
    assert skills.computer.calls == [("media", key)]


def test_timer(skills):
    assert skills.handle("set a timer for 5 minutes") == "Okay, 5 minute timer starting now."
    assert skills.computer.calls == [("timer", "set a timer for 5 minutes")]


def test_cancel_timer(skills):
    assert skills.handle("cancel the timer") == "Timer cancelled."
    assert skills.computer.timers.cancelled == 1


def test_cancelling_one_timer_leaves_the_others(skills):
    said = []
    timers = skills.computer.timers = Timers(announce=said.append, start_timer=FakeTimer)
    skills.computer.timer = timers.start
    for length in ("5 minutes", "10 minutes", "an hour"):
        timers.start(length)
    assert skills.handle("cancel the 10 minute timer") == "The 10 minute timer is cancelled."
    assert [t["text"] for t in timers.items()] == ["5 minute timer", "1 hour timer"]
    assert skills.handle("cancel the 10 minute timer") == "There's no 10 minute timer running."
    assert skills.handle("stop my timers") == "2 timers cancelled."
    timers.start("5 minutes")
    reply = skills.handle("cancel the timer and set a new one for 20 minutes")
    assert reply == "Okay, 20 minute timer starting now."
    assert [t["text"] for t in timers.items()] == ["20 minute timer"]


def test_cancelling_one_reminder_leaves_the_others(skills, tmp_path):
    reminders = Reminders(tmp_path / "r.json", print, FakeTimer, now=lambda: NOW)
    skills.computer.reminders = reminders
    reminders.add(NOW.replace(hour=17), "call your mother")
    reminders.add(NOW.replace(hour=18), "book the dentist")
    reminders.add(NOW.replace(day=17, hour=9), "water the plants")
    asked = skills.handle("cancel the reminder")
    assert asked.startswith("You have 3: call your mother, at 5 PM;") and "Which one?" in asked
    reply = skills.handle("cancel the reminder to call my mother")
    assert reply == "The reminder at 5 PM is cancelled: call your mother."
    reply = skills.handle("cancel the dentist reminder")
    assert reply == "The reminder at 6 PM is cancelled: book the dentist."
    reply = skills.handle("delete the reminder for tomorrow at 9")
    assert reply == "The reminder tomorrow at 9 AM is cancelled: water the plants."
    assert skills.handle("cancel the reminder about the car") is None  # the AI says there's none


def running_timers(skills, *lengths):
    """Real timers, set at 14:00, looked at 3 minutes and 20 seconds later."""
    clock = [NOW.timestamp()]
    timers = Timers(announce=print, start_timer=FakeTimer, clock=lambda: clock[0])
    skills.computer.timers, skills.computer.timer = timers, timers.start
    for length in lengths:
        timers.start(length)
    clock[0] += 200
    return timers


@pytest.mark.parametrize(
    "asked",
    [
        "how long is left on my timer",
        "how much time is left on the timer",
        "how much time do i have left on the timer",
        "how much longer is there on the timer",
        "how much longer does the timer have",
        "how long does my timer still have",
        "when does the timer end",
        "when will my timer go off",
        "whats left on the timer",
        "what timers are running",
        "do i have any timers running",
        "is the timer still running",
        "how long until the timer goes off",
        "how is the timer doing",
        "how much time is left",
        "how long is left on the 10 minute timer",
    ],
)
def test_how_long_a_timer_still_has(skills, asked):
    timers = running_timers(skills, "10 minutes")
    assert skills.handle(asked) == "Your 10 minute timer has 6 minutes 40 seconds left."
    assert len(timers.items()) == 1  # asking about it doesn't set another one


@pytest.mark.parametrize(
    "asked",
    [
        "add 5 minutes to the timer",
        "add 5 more minutes to my timer",
        "add another 5 minutes to the timer please",
        "put 5 more minutes on the timer",
        "give the timer 5 more minutes",
        "make the timer 5 minutes longer",
        "make my 10 minute timer 5 minutes longer",
        "let the timer run for another 5 minutes",
        "extend the timer by 5 minutes",
        "add 5 minutes to the 10 minute timer",
    ],
)
def test_a_timer_goes_on_for_longer(skills, asked):
    timers = running_timers(skills, "10 minutes", "an hour")
    old = FakeTimer.started[-2]
    assert skills.handle(asked) == "Okay, your 10 minute timer has 12 minutes left."
    assert [(t["text"], t["at"] - NOW.timestamp()) for t in timers.items()] == [
        ("10 minute timer", 900), ("1 hour timer", 3600)]  # fmt: skip
    assert old.cancelled
    old.fire()  # it was just about to ring
    assert len(timers.items()) == 2


def test_adding_time_without_a_timer(skills):
    running_timers(skills)
    assert skills.handle("add 5 minutes to the timer") == "There's no timer running."
    running_timers(skills, "10 minutes")
    asked = skills.handle("add 5 minutes to the 1 hour timer")
    assert asked == "There's no 1 hour timer running."


def test_how_long_several_timers_still_have(skills):
    running_timers(skills, "an hour", "5 minutes")
    assert skills.handle("what timers do i have") == (
        "2 timers are running: the 5 minute timer has 1 minute 40 seconds, "
        "the 1 hour timer has 57 minutes left."
    )
    asked = skills.handle("how long is left on the 1 hour timer")
    assert asked == "Your 1 hour timer has 57 minutes left."
    assert skills.handle("how long is left on the 20 minute timer") == (
        "There's no 20 minute timer running."
    )


def test_no_timer_running(skills):
    running_timers(skills)
    assert skills.handle("how long is left on my timer") == "There's no timer running."
    assert skills.handle("how much time is left") is None  # about something else, then


@pytest.mark.parametrize(
    "asked",
    [
        "how long is left on the pasta timer",  # the AI knows which one that is
        "why did the 10 minute timer not ring",
        "did my 10 minute timer ring",
        "make the timer 15 minutes",
        "change the timer to 15 minutes",
        "add 5 minutes to the pasta timer",
        "is a 10 minute timer enough for pasta",
    ],
)
def test_talking_about_a_timer_never_sets_another_one(skills, asked):
    timers = running_timers(skills, "10 minutes")
    assert skills.handle(asked) is None
    assert len(timers.items()) == 1


@pytest.mark.parametrize(
    "asked",
    ["timer for 5 minutes", "5 minute timer", "how about a 5 minute timer",
     "give me a 5 minute timer", "make a timer for 5 minutes", "i need a 5 minute timer",
     "let us do a 5 minute timer", "another timer for 5 minutes", "add a 5 minute timer"],
)  # fmt: skip
def test_the_ways_to_set_a_timer(skills, asked):
    timers = running_timers(skills)
    assert skills.handle(asked) == "Okay, 5 minute timer starting now."
    assert len(timers.items()) == 1


def test_lock(skills):
    assert skills.handle("lock my computer") == ""
    assert skills.computer.calls == [("lock",)]


def test_open_an_installed_app(skills):
    assert skills.handle("open the calculator") == "Opening Calculator."


def test_unknown_app_falls_through_to_claude(skills):
    assert skills.handle("open youtube") is None
    assert skills.computer.calls == []


@pytest.mark.parametrize(
    "request_text",
    ["play some jazz on spotify", "whats the weather", "stop the music now", "turn up the heat"],
)
def test_other_requests_are_not_mine(skills, request_text):
    assert skills.handle(request_text) is None


@pytest.mark.parametrize(
    "request_text", ["thanks", "thank you", "no thanks", "thats all", "never mind", "stop", "bye"]
)
def test_ending_the_conversation_needs_no_answer(skills, request_text):
    assert skills.handle(request_text) == ""  # handled, nothing to say, nothing sent to Claude
    assert skills.computer.calls == []


def test_errors_are_spoken(skills):
    def broken(key):
        raise ActionError("Media keys only work on Windows for now.")

    skills.computer.media = broken
    assert skills.handle("next song") == "Media keys only work on Windows for now."


# ----- volume, exactly -----


@pytest.mark.parametrize(
    "request_text, level",
    [
        ("set the volume to 75", 75),
        ("volume 30", 30),
        ("let the volume to 75 percent", 75),  # what Whisper once made of "set the volume"
        ("increase the volume to seventy", 70),
        ("turn the volume down to twenty five percent", 25),
        ("just decrease it to 50", None),  # no "volume": Claude knows what "it" is
        ("max volume", 100),
        ("volume to 300", None),
    ],
)
def test_exact_volume(skills, request_text, level):
    reply = skills.handle(request_text)
    if level is None:
        assert reply is None and skills.computer.calls == []
    else:
        assert reply == f"Volume at {level} percent."
        assert skills.computer.calls == [("volume", level)]


def test_mute_and_unmute_are_not_a_toggle(skills):
    assert skills.handle("mute") == "" and skills.handle("mute the laptop") == ""
    assert skills.handle("unmute") == "" and skills.handle("turn the sound back on") == ""
    assert skills.computer.calls == [("muted", True), ("muted", True), ("muted", False)] + [
        ("muted", False)
    ]


def test_asking_for_the_volume(skills):
    assert skills.handle("whats the volume") == "The volume is at 40 percent."


def test_spoken_numbers():
    assert spoken_number("75") == 75 and spoken_number("seventy five") == 75
    assert spoken_number("ten") == 10 and spoken_number("the method") is None


# ----- screen and battery -----


def test_brightness(skills):
    assert skills.handle("set the brightness to 80 percent") == "Brightness at 80 percent."
    assert skills.handle("brighter") == "" and skills.computer.light == 100
    assert skills.handle("dim the screen") == "" and skills.computer.light == 80
    assert skills.handle("lower the brightness") == "" and skills.computer.light == 60


def test_battery(skills):
    assert skills.handle("how much battery do i have") == (
        "The battery is at 79 percent and charging."
    )
    skills.computer.power = (15, False)
    assert skills.handle("whats my battery level") == "The battery is at 15 percent."
    skills.computer.power = None
    assert skills.handle("battery") == "This computer doesn't have a battery."


def test_screenshot(skills):
    assert skills.handle("take a screenshot") == "Saved a screenshot in your Screenshots folder."
    assert skills.computer.calls == [("screenshot",)]


@pytest.mark.parametrize(
    "request_text, action",
    [
        ("minimize this window", "minimize"),
        ("maximise the window", "maximize"),
        ("close this window", "close"),
        ("show the desktop", "desktop"),
        ("switch window", "switch"),
    ],
)
def test_window_controls(skills, request_text, action):
    assert skills.handle(request_text) == ""
    assert skills.computer.calls == [("window", action)]


# ----- time, reminders -----


def rung(skills, tmp_path, *, reminder="", timer="", minutes_ago=1):
    """A reminder or timer that just rang; {what rings, when}: what is set after that."""
    clock = [NOW - timedelta(minutes=minutes_ago)]
    timers = Timers(print, FakeTimer, clock=lambda: clock[0].timestamp())
    reminders = Reminders(tmp_path / "r.json", print, FakeTimer, now=lambda: clock[0])
    skills.computer = Computer(timers=timers, reminders=reminders, now=lambda: clock[0])
    skills.computer.reminders.add(NOW + timedelta(days=1), "water the plants")
    if reminder:
        reminders.add(clock[0], reminder)
        FakeTimer.started[-1].fire()
    if timer:
        timers.start(timer)
        FakeTimer.started[-1].fire()
    clock[0] = NOW
    return lambda: [(r["text"], datetime.fromtimestamp(r["at"]))
                    for r in reminders.items() + timers.items()
                    if r["text"] != "water the plants"]  # fmt: skip


@pytest.mark.parametrize(
    ("asked", "back", "at"),
    [
        ("Snooze", "in 10 minutes", NOW.replace(minute=10)),
        ("snooze it", "in 10 minutes", NOW.replace(minute=10)),
        ("Snooze the reminder for 5 minutes.", "in 5 minutes", NOW.replace(minute=5)),
        ("snooze for half an hour", "in 30 minutes", NOW.replace(minute=30)),
        ("snooze 20 minutes", "in 20 minutes", NOW.replace(minute=20)),
        ("Snooze that until 5:30", "at 5:30 PM", NOW.replace(hour=17, minute=30)),
        ("remind me again", "in 10 minutes", NOW.replace(minute=10)),
        ("Remind me again in an hour", "in 1 hour", NOW.replace(hour=15)),
        ("remind me again later", "in 10 minutes", NOW.replace(minute=10)),
        ("Remind me about that again in 15 minutes", "in 15 minutes", NOW.replace(minute=15)),
        ("remind me again tomorrow at 9", "tomorrow at 9 AM", NOW.replace(day=17, hour=9)),
        ("5 more minutes", "in 5 minutes", NOW.replace(minute=5)),
        ("give me another 5 minutes", "in 5 minutes", NOW.replace(minute=5)),
    ],
)
def test_a_reminder_that_rang_rings_again(skills, tmp_path, asked, back, at):
    left = rung(skills, tmp_path, reminder="call your mother")
    said = skills.handle(normalize(asked), asked)
    assert said == f"Okay, again {back}: call your mother."
    assert left() == [("call your mother", at)]


def test_a_timer_that_rang_starts_again(skills, tmp_path):
    left = rung(skills, tmp_path, reminder="call your mother", timer="8 minutes")
    assert skills.handle("snooze for 5 minutes") == "Okay, 5 minute timer starting now."
    assert left() == [("5 minute timer", NOW.replace(minute=5))]


def test_with_nothing_that_rang(skills, tmp_path):
    left = rung(skills, tmp_path, reminder="call your mother", minutes_ago=90)
    assert skills.handle("snooze") == "There's nothing to snooze."
    assert skills.handle("remind me again in 10 minutes") is None  # the AI knows about what
    assert skills.handle("5 more minutes") is None
    assert left() == []


def test_more_time_only_counts_right_after_it_rang(skills, tmp_path):
    left = rung(skills, tmp_path, reminder="call your mother", minutes_ago=5)
    assert skills.handle("5 more minutes") is None  # about something else by now
    assert skills.handle("snooze") == "Okay, again in 10 minutes: call your mother."
    assert len(left()) == 1


@pytest.mark.parametrize("asked", ["snooze the meeting with Sam", "remind me again to be nice",
                                   "snooze until the meeting is over", "tell me again later",
                                   "no more music"])  # fmt: skip
def test_what_is_not_a_snooze(skills, tmp_path, asked):
    left = rung(skills, tmp_path, reminder="call your mother")
    assert skills.handle(asked, asked) in (None, "")
    assert left() == []


def test_a_new_reminder_said_with_again(skills, tmp_path):
    left = rung(skills, tmp_path, reminder="water the garden")
    said = skills.handle("remind me again to call mom in 20 minutes",
                         "Remind me again to call mom in 20 minutes")  # fmt: skip
    assert said == "Okay, I'll remind you to call mom in 20 minutes."
    assert left() == [("call mom", NOW.replace(minute=20))]


def test_time_and_date(skills):
    assert skills.handle("what time is it") == "It's 2 PM."
    assert skills.handle("whats the date") == "It's Monday, November 16."


@pytest.mark.parametrize(
    "said, when, what, spoken",
    [
        (
            "to call my mother in 20 minutes",
            NOW.replace(minute=20),
            "call my mother",
            "in 20 minutes",
        ),
        ("in an hour to stretch", NOW.replace(hour=15), "stretch", "in 1 hour"),
        (
            "at 5:30 PM to leave for the gym.",
            NOW.replace(hour=17, minute=30),
            "leave for the gym",
            "at 5:30 PM",
        ),
        (
            "to check in with Bob in 5 minutes",
            NOW.replace(minute=5),
            "check in with Bob",
            "in 5 minutes",
        ),
        (
            "to take out the bins tomorrow at 8",
            NOW.replace(day=17, hour=8),
            "take out the bins",
            "tomorrow at 8 AM",
        ),
        (
            "that the oven is on in ten minutes",
            NOW.replace(minute=10),
            "the oven is on",
            "in 10 minutes",
        ),
    ],
)
def test_reminders_are_understood(said, when, what, spoken):
    assert parse_reminder(said, NOW) == (when, what, spoken)


@pytest.mark.parametrize(
    "said, when, what",
    [
        # the part of the day belongs to the time
        ("at 8 in the morning to call mom", NOW.replace(day=17, hour=8), "call mom"),
        ("tomorrow at 8 in the evening to call mom", NOW.replace(day=17, hour=20), "call mom"),
        ("this evening at 7 to call mom", NOW.replace(hour=19), "call mom"),
        ("on Friday evening to call mom", NOW.replace(day=20, hour=18), "call mom"),
        ("to water the plants this evening", NOW.replace(hour=18), "water the plants"),
        ("tomorrow to call the bank", NOW.replace(day=17, hour=9), "call the bank"),
        # times as they are spoken
        ("at half past five to leave", NOW.replace(hour=17, minute=30), "leave"),
        ("at 10 to 5 to go home", NOW.replace(hour=16, minute=50), "go home"),
        ("an hour from now to call mom", NOW.replace(hour=15), "call mom"),
        # the first time is when, the second one is part of the task
        ("at 5 to call Bob about the meeting at 6", NOW.replace(hour=17),
         "call Bob about the meeting at 6"),
        ("in 5 minutes that the train leaves in 20 minutes", NOW.replace(minute=5),
         "the train leaves in 20 minutes"),
        ("tomorrow to call Bob about the meeting on Friday", NOW.replace(day=17, hour=9),
         "call Bob about the meeting on Friday"),
        ("at 6 to buy food for tomorrow", NOW.replace(hour=18), "buy food for tomorrow"),
        ("to call Bob about Friday's meeting at 5", NOW.replace(hour=17),
         "call Bob about Friday's meeting"),
    ],
)  # fmt: skip
def test_reminders_as_people_say_them(said, when, what):
    assert parse_reminder(said, NOW)[:2] == (when, what)


@pytest.mark.parametrize(
    "said",
    [
        "every day at 8 to stretch",  # a routine
        "to take my pills daily at 8",
        "each morning at 7 to run",
        "at 5 or 6 to call mom",
        "tomorrow after lunch to call mom",
        "to buy food for tomorrow",
        "that the meeting is at 5",  # when it is, not when to say it
        "about that in 10 minutes",
        "this morning at 9 to call mom",  # over
    ],
)
def test_what_a_reminder_leaves_to_the_ai(said):
    assert parse_reminder(said, NOW) is None


def test_a_reminder_is_said_back_as_it_was_asked(skills):
    for said, back in (
        ("that I am on call at 9 PM", "that you are on call at 9 PM"),
        ("about the 9 AM meeting at 5", "about the 9 AM meeting at 5 PM"),
    ):
        reply = skills.handle(f"remind me {said}".lower(), f"Remind me {said}.")
        assert reply == f"Okay, I'll remind you {back}."


def test_a_reminder_without_a_time_is_for_claude(skills):
    assert parse_reminder("to be nice", NOW) is None
    assert skills.handle("remind me to be nice", "Remind me to be nice.") is None


def test_setting_listing_and_cancelling_reminders(skills):
    reply = skills.handle(
        "remind me to call my mother in 20 minutes", "Remind me to call my mother in 20 minutes."
    )
    assert reply == "Okay, I'll remind you to call your mother in 20 minutes."
    assert skills.computer.reminders.items == [(NOW.replace(minute=20), "call your mother")]
    assert skills.handle("what are my reminders") == "You have 1: call your mother, at 2:20 PM."
    assert skills.handle("cancel my reminders") == "Your reminders are cancelled."
    assert skills.handle("do i have any reminders") == "You have no reminders."


# ----- notes, typing, sums -----


def test_notes_keep_your_own_words(skills):
    said = "Take a note: the Wi-Fi password is Blue-42!"
    assert skills.handle("take a note the wifi password is blue42", said) == "Noted."
    assert skills.computer.notes.lines == ["the Wi-Fi password is Blue-42!"]
    assert skills.handle("read my notes") == "Your latest notes: the Wi-Fi password is Blue-42!."
    assert skills.handle("open my notes") == "" and skills.computer.calls == [("open_notes",)]


def test_no_notes_yet(skills):
    assert skills.handle("what are my notes") == "You have no notes."


def test_typing_what_you_dictate(skills):
    assert skills.handle("type best regards sam", "Type: Best regards, Sam.") == ""
    assert skills.computer.calls == [("type", "Best regards, Sam.")]


def test_quick_maths(skills):
    assert skills.handle("whats 15 of 80", "What's 15% of 80?") == "That's 12."
    assert skills.handle("what is 12 times 12") == "That's 144."
    assert skills.handle("what is the capital of japan") is None


# ----- talking -----


def test_repeat_that():
    said = ["It's sunny in Cairo."]
    skills = LocalSkills(FakeComputer(), last_reply=lambda: said[-1])
    assert skills.handle("repeat that") == "It's sunny in Cairo."
    assert skills.handle("say that again please") == "It's sunny in Cairo."
    assert LocalSkills(FakeComputer()).handle("pardon") == "I haven't said anything yet."


def test_what_can_you_do(skills):
    assert skills.handle("what can you do") == HELP


@pytest.mark.parametrize(
    "text",
    [
        "i got it i got it thanks",
        "oh no okay okay got it",
        "okay thanks bye",
        "alright got it thank you",
    ],
)
def test_compound_closers_are_handled_locally(skills, text):
    assert skills.handle(text) == ""


# ----- what you say while Abdoh is talking -----


def test_what_an_interruption_means():
    from abdoh.local_skills import interruption_kind

    cases = {
        "nothing": ["", "Um.", "uh, hmm", "mm hmm", "Er..."],
        "backchannel": ["Okay.", "Yeah, right.", "I see", "Go on", "Got it", "Alright", "wow"],
        "stop": [
            "Wait.",
            "Hold on a second",
            "Thanks!",
            "Stop.",
            "Be quiet please",
            "Enough",
            "That's enough",
            "no",
            "never mind",
            "shh",
        ],  # fmt: skip
        "request": [
            "What about tomorrow?",
            "Okay, and what about Paris?",
            "stop the music",
            "wait what did you say about the capital",
            "open notepad",
        ],  # fmt: skip
    }
    for kind, texts in cases.items():
        for text in texts:
            assert interruption_kind(text) == kind, text


# ----- reminders on any day (ABDOH_EPIC_14.md, story 184) -----

DEC7 = datetime(2026, 12, 7, 10, 39)  # a Monday morning: when "the 17th" went wrong


@pytest.mark.parametrize(
    "said, when, what, spoken",
    [
        (
            "on the seventeenth of December uh to call my sister and ask her to watch a movie?",
            datetime(2026, 12, 17, 9, 0),
            "call my sister and ask her to watch a movie",
            "on Thursday, December 17 at 9 AM",
        ),
        (  # Claude's own words before story 184
            "at December 17 at 10:00, to call your sister",
            datetime(2026, 12, 17, 10, 0),
            "call your sister",
            "on Thursday, December 17 at 10 AM",
        ),
        (  # ... and since: a date and a 24-hour time
            "at 2026-12-17 10:00, to call your sister",
            datetime(2026, 12, 17, 10, 0),
            "call your sister",
            "on Thursday, December 17 at 10 AM",
        ),
        (
            "to pay rent on the first of January",
            datetime(2027, 1, 1, 9, 0),
            "pay rent",
            "on Friday, January 1, 2027 at 9 AM",
        ),
        (
            "on Friday at 5 to leave early",
            datetime(2026, 12, 11, 17, 0),
            "leave early",
            "Friday at 5 PM",
        ),  # fmt: skip
        (
            "to call Bob on 17/12 at 14:30",
            datetime(2026, 12, 17, 14, 30),
            "call Bob",
            "on Thursday, December 17 at 2:30 PM",
        ),  # fmt: skip
        (
            "in 3 days to water the plants",
            datetime(2026, 12, 10, 9, 0),
            "water the plants",
            "Thursday at 9 AM",
        ),  # fmt: skip
        (
            "to buy milk next Monday in the evening",
            datetime(2026, 12, 14, 18, 0),
            "buy milk",
            "on Monday, December 14 at 6 PM",
        ),  # fmt: skip
        (
            "to call mom on the 20th",
            datetime(2026, 12, 20, 9, 0),
            "call mom",
            "on Sunday, December 20 at 9 AM",
        ),  # fmt: skip
        (
            "Dec 24th, 2027 at 7 pm to open gifts",
            datetime(2027, 12, 24, 19, 0),
            "open gifts",
            "on Friday, December 24, 2027 at 7 PM",
        ),  # fmt: skip
        (
            "on December twenty-first at 8:15 am to book the train",
            datetime(2026, 12, 21, 8, 15),
            "book the train",
            "on Monday, December 21 at 8:15 AM",
        ),  # fmt: skip
    ],
)
def test_reminders_on_any_day(said, when, what, spoken):
    assert parse_reminder(said, DEC7) == (when, what, spoken)


def test_a_day_that_passed_this_year_is_next_years():
    when, _, _ = parse_reminder("on March 3 to renew the passport", DEC7)
    assert when == datetime(2027, 3, 3, 9, 0)


def test_the_times_that_worked_before_still_do():
    assert parse_reminder("to take out the bins tomorrow at 8", DEC7)[0] == datetime(2026, 12, 8, 8)
    assert parse_reminder("to call mom in 20 minutes", DEC7)[0] == datetime(2026, 12, 7, 10, 59)


@pytest.mark.parametrize(
    "said",
    [
        "today i asked you to remind me on 17 December to call my sister. why in my phone the "
        "timer shows that you will remind me today at 22:00?",
        "will you remind me here or on the phone?",
        "did you remind me about the dentist",
    ],
)
def test_a_question_about_a_reminder_is_not_a_new_one(skills, said):
    assert skills.handle(said.lower(), said) is None
    assert skills.computer.reminders.items == []


def test_a_reminder_asked_for_politely_is_set(skills):
    said = "Uh can you remind me on the seventeenth of December to call my sister?"
    reply = skills.handle(said.lower(), said)
    assert reply == "Okay, I'll remind you to call your sister on Thursday, December 17 at 9 AM."


@pytest.mark.parametrize(
    "phrase",
    [
        "Uh start controlling my screen.",
        "Start controlling my screen again.",
        "Um, control my laptop again please",
        "Turn control mode back on",
        "Go ahead and control my computer now",
    ],
)
def test_start_control_matches_spoken_fillers_and_again(phrase):
    from abdoh.local_skills import start_control

    assert start_control(phrase) is True


@pytest.mark.parametrize(
    "phrase",
    [
        "Why are you controlling my screen?",
        "Don't control the monitor",
        "Stop controlling my screen",
    ],
)
def test_start_control_rejects_questions_and_stops(phrase):
    from abdoh.local_skills import start_control

    assert start_control(phrase) is False


def test_leading_hesitation_fillers_still_hit_local_skills(skills):
    from abdoh.commands.matcher import strip_leading_fillers

    assert strip_leading_fillers("uh play the music") == "play the music"
    assert strip_leading_fillers("um uh turn off the lamps") == "turn off the lamps"
    assert strip_leading_fillers("uh") == "uh"
    assert strip_leading_fillers("uh hmm") == "uh hmm"
    assert strip_leading_fillers("uh huh") == "uh huh"

    assert skills.handle("uh play the music", "Uh play the music.") == ""
    assert skills.computer.calls[-1] == ("media", "play_pause")
    assert skills.handle("can you uh pause the music", "Can you uh pause the music?") == ""
    assert skills.computer.calls[-1] == ("media", "play_pause")
    assert skills.handle("um type hello world", "Um, type hello world") == ""
    assert skills.computer.calls[-1] == ("type", "hello world")
