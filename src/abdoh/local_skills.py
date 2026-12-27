"""Things Abdoh does instantly by itself, without Claude: timers and reminders, volume and
brightness, media keys, notes, quick maths, typing what you dictate, screenshots, the window in
front, locking the computer, and opening any installed app. Your own commands come first."""

import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta

from abdoh.commands.actions import ActionError
from abdoh.commands.matcher import normalize, strip_leading_fillers, strip_leading_fillers_raw
from abdoh.computer import _NUMBERS, NO_TIMER, parse_duration, spoken_length
from abdoh.desk import (
    CLOCK,
    TIMES,
    WEEKDAYS,
    calculate,
    clock_text,
    find_day,
    parse_clock,
    time_on,
)
from abdoh.system_skills import Done
from abdoh.wakeup import WakeUpError
from abdoh.wakeup_words import keeps_on

log = logging.getLogger(__name__)

_POLITE = re.compile(r"^(?:(?:can|could|would) you |please )|(?: please| for me)$")

_MEDIA = {
    "volume_up": r"(?:turn )?(?:the )?volume up|turn it up|louder|(?:increase|raise) the volume",
    "volume_down": r"(?:turn )?(?:the )?volume down|turn it down|quieter"
    r"|(?:decrease|lower) the volume",
    "play_pause": r"pause|play|resume|play (?:the )?(?:music|song|video|track)"
    r"|(?:pause|stop|resume)(?: the| this| that| my)?(?: [a-z]+)? (?:music|song|video|track)",
    "next": r"next(?: song| track| one)?|skip(?: this| it)?(?: song| track)?",
    "previous": r"previous(?: song| track)?|(?:go )?back a (?:song|track)|last (?:song|track)",
}
_MEDIA_PATTERNS = {key: re.compile(rf"(?:{pattern})") for key, pattern in _MEDIA.items()}
_SOUND = r"(?:the |my )?(?:volume|sound|audio|laptop|computer|pc|speakers?)"
_MUTE = re.compile(rf"mute(?: {_SOUND})?|turn (?:the )?(?:sound|volume) off|silence")
_UNMUTE = re.compile(rf"unmute(?: {_SOUND})?|turn (?:the )?(?:sound|volume)(?: back)? on")
_LEVEL = r"(?P<level>\d{1,3}|[a-z]+(?: [a-z]+)?)(?: percent)?"
_SET = r"(?:set|change|turn|put|make|bring|raise|lower|increase|decrease|let|get)"
_VOLUME = re.compile(
    rf"(?:{_SET} )?(?:the |my )?(?:volume|sound)(?: level)?(?: up| down)? (?:to |at )?{_LEVEL}"
)
_VOLUME_MAX = re.compile(r"(?:max(?:imum)?|full) volume|volume (?:to )?(?:max(?:imum)?|full)")
_ASK_VOLUME = re.compile(r"(?:whats|what is|hows|how is) the volume|how loud is it")
_BRIGHTNESS = re.compile(
    rf"(?:{_SET} )?(?:the |my )?(?:screen )?brightness(?: up| down)? (?:to |at )?{_LEVEL}"
)
_BRIGHTER = re.compile(
    r"(?:turn |make )?(?:the |my )?(?:screen )?(?:brightness up|brighter)"
    r"|(?:increase|raise) the brightness|make (?:it|the screen) brighter"
)
_DIMMER = re.compile(
    r"(?:turn |make )?(?:the |my )?(?:screen )?(?:brightness down|dimmer)"
    r"|(?:decrease|lower|reduce) the brightness|dim (?:the |my )?screen"
    r"|make (?:it|the screen) (?:dimmer|darker)"
)
_BATTERY = re.compile(
    r"(?:whats|what is|hows|how is|check) (?:the |my )?battery(?: level| percentage| percent)?"
    r"|how much battery(?: (?:do i have|is left|is there))?(?: left)?|battery(?: level)?"
)
_TIME = re.compile(r"(?:whats|what is) the time|what time is it(?: now)?|(?:tell me )?the time")
_DATE = re.compile(
    r"(?:whats|what is) (?:the|todays) date|what day is it(?: today)?|whats today"
    r"|what is today|(?:whats|what is) the day(?: today)?"
)
_CANCEL_TIMER = re.compile(r"\b(?:cancel|stop|delete|clear|remove)\b.*\btimers?\b")
_CANCEL_ONE_TIMER = re.compile(
    r"(?:cancel|stop|delete|clear|remove) (?:the |my )?(?P<which>.+) timer(?: please)?"
)
_AND_A_NEW_ONE = re.compile(r"\b(?:and|then) (?:set|start|make|put)\b(?P<new>.+)")
_TIMER = re.compile(r"\btimers?\b")
# "How long is left on my timer?", "what timers are running?", "when does the pasta timer end?"
_WHICH_TIMER = r"(?:the |my |that |this |all (?:of )?(?:the |my )?)?(?P<which>\S.*? )?timers?"
_STILL = r"(?: (?:is there|is|do i have|have i got|does it have|has it got))?(?: still)?"
_ASK_TIMERS = [
    re.compile(pattern)
    for pattern in (
        rf"(?:how (?:long|much(?: time| longer)?)|(?:whats|what is|what time is)){_STILL}"
        rf"(?: left| remaining| to go)? (?:on|for|in|until|till|before|of) {_WHICH_TIMER}"
        r"(?: (?:is (?:done|over|up|finished)|ends|rings|goes off|finishes|runs out))?",
        rf"how (?:long|much(?: time| longer)?) (?:does|do|is|has|will) {_WHICH_TIMER}"
        r"(?: still)?(?: (?:have|got|has|take|run|need))?(?: still)?(?: left| remaining| to go)?",
        rf"when (?:does|do|will|is) {_WHICH_TIMER}"
        r" (?:end|ring|go off|finish|be (?:done|over|up)|done|over|up|run out)",
        r"(?:what|which|how many) timers?(?: (?:are|is|do i have|have i got))(?: there)?"
        r"(?: still)?(?: running| set| on| going| active| left)?",
        r"(?:do i have|have i got|are there|is there) (?:any |a |some )?timers?(?: still)?"
        r"(?: running| set| on| going| active| left)?",
        rf"(?:is|are) {_WHICH_TIMER}(?: still)? (?:running|on|going|active|set)",
        r"(?:list|show|read|check|whats|what are|hows|how is|how are)(?: me)? "
        rf"{_WHICH_TIMER}(?: (?:doing|on|at))?",
    )
]
# Said without the word "timer": only about a timer that's running.
_ASK_LEFT = re.compile(r"how (?:long|much(?: time| longer)?)(?: is| do i have)? (?:left|to go)")
# "Add 5 minutes to the timer", "give my timer another minute", "extend it by an hour".
_LONGER_TIMER = [
    re.compile(pattern)
    for pattern in (
        rf"(?:add|put|give me) (?P<more>.+?) (?:to|on|onto) {_WHICH_TIMER}",
        rf"(?:extend|lengthen|prolong) {_WHICH_TIMER} (?:by|for|with) (?P<more>.+)",
        rf"(?:give|make|let|run) {_WHICH_TIMER}(?: (?:run|go on|last))?(?: for)? "
        r"(?P<more>(?:another|an extra) .+|.+ (?:more|longer)|.+? (?:more|extra) .+)",
    )
]
_EXTRA = re.compile(r"\b(?:another|an extra|extra|more|longer)\b")
# A question about a timer, or a change to one, is never a new timer.
_NOT_A_NEW_TIMER = re.compile(
    r"(?:how|what)(?! about\b)|whats|hows|when|why|who|which|where|is|are|was|were|has|did|does"
    r"|tell|show|list|check|extend|shorten|change|(?:give|make|let) (?:the|my|that|this)"
    r"|add .*(?:to|on|onto) (?:the|my|that|this)"
)
# "remind me ..." as a request: at the start, after a few filler or polite words. A question
# about a reminder ("why will you remind me at 10?") is for the AI, never a new reminder.
_REMIND = re.compile(
    r"^\W*(?:(?:uh|um|so|okay|ok|oh|and|hey|hi|yo|well|also|abdoh|please)\b\W*)*"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:also\s+)?)?(?:please\s+)?"
    r"remind me\b(?P<rest>.*)",
    re.I | re.S,
)
# "Snooze", "remind me again in 10 minutes", "snooze it until 5": what rang last, once more.
_RANG = r"(?: (?:(?:about |of )?(?:it|that|this)|(?:the |that |my )?(?:reminder|timer)))?"
_SNOOZE = re.compile(
    rf"(?:snooze{_RANG}|remind me{_RANG} again)(?P<when>"
    r"(?: (?:in|for|until|till|at|on|by|this|tomorrow|tonight|another|later|\d|an?|half) ?.*)?)"
)
_ANOTHER_FEW = re.compile(  # "5 more minutes", right after it rang
    r"(?:(?:just|give me|i need) )*(?P<more>another .+|an extra .+|.+? (?:more|extra) .+)"
)
_UNTIL = re.compile(r"^ (?:for|until|till|by|later)\b")
SNOOZE = "10 minutes"
_LIST_REMINDERS = re.compile(
    r"(?:what are|whats|show|list|read)(?: me)? my reminders|do i have (?:any )?reminders"
)
_CANCEL_REMINDERS = re.compile(
    r"(?:cancel|delete|clear|remove) (?P<all>all )?(?:of )?(?:my |the )?reminder(?P<many>s)?"
)
_CANCEL_ONE_REMINDER = re.compile(
    r"(?:cancel|delete|clear|remove|forget) (?:the |my )?(?P<before>.*?) ?\breminder\b(?P<after>.*)"
)
_AGAIN = re.compile(r"^\W*again\b", re.I)  # "remind me again to call mom at 5"
_SMALL_WORDS = {"a", "an", "the", "my", "your", "to", "about", "for", "that", "at", "on", "in",
                "of", "me", "and", "please", "one"}  # fmt: skip
_NOTE = re.compile(
    r"^(?:(?:take|make|add|write|save)(?: down)? a (?:quick )?note|note to self|note down"
    r"|note that|make a note of)[\s,:.-]*(?:that |saying |to say |to )?(?P<text>.+)$",
    re.I | re.S,
)
_READ_NOTES = re.compile(
    r"(?:read|show|tell)(?: me)? my (?:last |latest |recent )?notes?|what are my notes"
    r"|whats in my notes"
)
_OPEN_NOTES = re.compile(r"open my notes?")
_TYPE = re.compile(r"^(?:type|dictate)[\s,:]+(?P<text>.+)$", re.I | re.S)
_SCREENSHOT = re.compile(
    r"(?:take|grab|capture|save) a screenshot|screenshot|capture (?:the|my) screen"
    r"|take a picture of (?:the|my) screen"
)
_WINDOWS = {
    "minimize": r"minimi[sz]e(?: this| the| that)?(?: window| app)?",
    "maximize": r"maximi[sz]e(?: this| the| that)?(?: window| app)?"
    r"|make (?:this|the) window (?:bigger|full screen)",
    "restore": r"restore(?: this| the| that)? window",
    "close": r"close (?:this|the|that) (?:window|app)",
    "desktop": r"show (?:me )?(?:the |my )?desktop|minimi[sz]e (?:everything|all windows)",
    "switch": r"switch (?:window|windows|app|apps)|(?:go to (?:the )?)?(?:next|other) window",
}
_WINDOW_PATTERNS = {key: re.compile(pattern) for key, pattern in _WINDOWS.items()}
_REPEAT = re.compile(
    r"repeat(?: that| it)?|say (?:that|it) again|(?:come|say) again|what did you say|pardon"
)
_HELP = re.compile(r"what can (?:you do|i say|i ask(?: you)?)|help(?: me)?|what do you do")
# Ways to end the conversation after a reply: nothing to do, and nothing more to listen for.
# "The lamp" or "the lights": all of your lamps; and the words around what you want them to do.
_LAMP_WORDS = ("lamps", "lights", "lamp", "light")
_LAMP_FILLER = re.compile(
    r"\b(?:turn|switch|set|make|change|put|the|my|to|into|at|please|colou?r|brightness|a|it|both"
    r"|all|of)\b"
)
# Abdoh's name however speech recognition wrote it ("abdo", "abdu", "abdou", "abdul").
_NAME = r"(?:(?:hey|ya) )?ab ?d(?:oh?|oo|ou|u|ul)"
_DONE_PART = (
    r"thanks a lot|thank you very much|thank you|thanks|thats all|thats it"
    r"|never mind|nevermind|nothing|nope|no|stop|cancel|goodbye|bye|okay|ok"
    r"|alright|all right|great|perfect|cool|awesome|i got it|got it|good|nice"
    r"|done|thats great|thats perfect|sounds good"
)
_DONE = re.compile(rf"(?:oh )?(?:{_DONE_PART})(?: (?:{_DONE_PART})){{0,4}}(?: {_NAME})?")
# What you might say while Abdoh is talking: sounds, "I'm listening", and "be quiet".
_FILLER = re.compile(r"(?:(?:uh|um|umm|hmm|hm|mm|mmm|ah|er|erm|oh|heh|hehe|ha|haha|hah)\s*)+")
_BACKCHANNEL = re.compile(
    r"(?:okay|ok|yeah|yes|yep|right|i see|got it|sure|uh huh|mm hmm|mhm|wow|nice|cool|really"
    r"|oh|alright|all right|go on|continue|keep going|and|so)(?: (?:okay|ok|yeah|right|sure))?"
)
_HUSH = re.compile(
    r"(?:okay |ok )?(?:wait|hold on|one second|one sec|one moment|just a (?:second|moment)|enough"
    r"|thats enough|be quiet|quiet|shut up|stop talking|stop it|pause|shh+|hush)"
    rf"(?: (?:please|{_NAME}|a second|a moment))?"
)
# "Shut up", "I'm not talking to you": the conversation is over, now, without a word, and
# Abdoh goes back to waiting for its wake word. (Not "pause" or "stop listening": those do
# other things.)
_DISMISS = re.compile(
    r"(?:(?:no|sorry|oh|okay|ok|hey|dude|bro|please|just) )*"
    r"(?:shut up|shut it|be quiet|keep quiet|quiet|silence|stop talking|hush|shh+"
    r"|(?:(?:im|i am|i was) not|i wasnt|im not|not) talking to you"
    r"|(?:im|i am|i was) talking to (?:someone else|somebody else|my \w+|him|her|them)"
    r"|(?:that|this|it) (?:wasnt|isnt|was not|is not) (?:for|to|meant for) you"
    r"|not (?:you|for you|to you|now)|(?:nobody|no one) (?:asked|was talking to) you"
    r"|i didnt ask you|go away|leave me alone|forget it|ignore (?:that|me|it|this))"
    rf"(?: (?:please|now|ok|okay|thanks|bro|dude|man|{_NAME}))*"
)
# Words around a "stop" that change nothing: "uh okay you can stop now", "yeah just shut up".
_AROUND = (
    r"uh|um|umm|hmm|oh|ah|er|so|and|but|yeah|yes|no|nope|okay|ok|alright|all right|well|hey"
    r"|dude|bro|man|please|just|now|then|sorry|actually|look|seriously|guys|i said|i told you"
    r"|thanks|thank you"
)
_LEAD = rf"(?:(?:{_AROUND}|{_NAME}) )*"
_ASK = r"(?:(?:you can|you could|can you|could you|would you|will you|i want you to|you should|you need to|you have to) )?"  # noqa: E501
_TAIL = (
    r"(?: (?:now|for now|for a (?:bit|while|second|moment|minute)|please|thanks|thank you"
    rf"|anymore|any more|then|ok|okay|already|right now|man|bro|dude|{_NAME}))*"
)
# "Stop listening", in any words: the conversation ends at once, without a word, and Abdoh
# doesn't listen for more (the wake word again). A watch of the screen ends too.
_STOP_LISTENING = re.compile(
    rf"{_LEAD}{_ASK}(?:(?:stop|quit) listening(?: to (?:me|us|everything|anything|this|that|them))?"  # noqa: E501
    r"|(?:dont|do not) listen(?: to (?:me|us|this|that|anything))?"
    r"|(?:ill|i will|well|we will) (?:call|wake) you (?:when|if) (?:i|we) need you)"
    rf"{_TAIL}"
)
_NOT_NEGATED = r"(?<!dont )(?<!do not )(?<!never )(?<!not )"
# ... not "don't stop listening", and not "stop listening to music".
_STOP_LISTENING_IN = re.compile(
    rf"{_NOT_NEGATED}(?<!did you )\b(?:stop|quit) listening\b"
    r"(?! to (?!(?:me|us|everything|anything|this|that|them)\b))|\bdont listen to (?:me|us)\b"
)
# "Pause listening": Abdoh asks first, then hears nothing but "Abdoh, start listening".
_PAUSE_LISTENING = re.compile(
    rf"{_LEAD}{_ASK}(?:pause (?:your )?listening|(?:turn|switch) (?:off )?your (?:mic|microphone"
    r"|listening)(?: off)?|mute (?:your (?:mic|microphone)|yourself))"
    rf"{_TAIL}"
)
_PAUSE_LISTENING_IN = re.compile(r"\bpause (?:your )?listening\b")
# ... and back: "Abdoh, start listening", "you can listen again", "wake up".
_START_LISTENING = re.compile(
    rf"{_LEAD}{_ASK}(?:start listening|listen again|resume listening|listen to me(?: again)?"
    r"|you can listen|wake up|im back|i need you)(?: again)?" + _TAIL
)
# Being told to be quiet, in more words than _DISMISS knows: "you can stop now", "stop stop",
# "shut up, shut up". The conversation is over, without a word.
_STOP_WORDS = (
    r"stop|stop it|stop that|enough|thats enough|shut up|shut it|shut the (?:fuck|hell|heck) up"
    r"|be quiet|keep quiet|quiet|stop talking|hush|shh+|silence"
)
_STOP = re.compile(rf"{_LEAD}{_ASK}(?:{_STOP_WORDS})(?: (?:{_STOP_WORDS}))*{_TAIL}")
_STOP_IN = re.compile(
    r"\b(?:shut (?:the (?:fuck|hell|heck) )?up|shut it|stop talking|be quiet|keep quiet"
    r"|stop stop)\b"
)
# The first word of a short request ("open notepad", "what time"): not a stray fragment.
_REQUEST_START = re.compile(
    r"(?:open|close|play|pause|set|turn|call|search|show|start|go|take|make|tell|find|read"
    r"|send|put|remind|mute|unmute|skip|next|lower|raise|repeat|say|type|add|cancel|what"
    r"|who|where|when|why|how|which|louder|quieter)\b"
)
_LOCK = re.compile(r"lock (?:my |the )?(?:computer|pc|laptop|screen|workstation)")
# One app's volume in the mixer: "lower the browser", "set spotify to 20 percent".
_APP = r"(?:the |my )?(?P<app>[a-z][a-z0-9 ]{1,30}?)(?: volume| sound| audio)?"
_APP_SET = re.compile(rf"(?:set|turn|put|change|make) {_APP} (?:to|at) {_LEVEL}")
_APP_DOWN = [
    re.compile(rf"(?:lower|turn down|decrease|reduce|quieten) {_APP}"),
    re.compile(rf"turn {_APP} down"),
    re.compile(rf"make {_APP} quieter"),
]
_APP_UP = [
    re.compile(rf"(?:raise|turn up|increase|boost) {_APP}"),
    re.compile(rf"turn {_APP} up"),
    re.compile(rf"make {_APP} louder"),
]
_APP_MUTE = re.compile(rf"mute {_APP}")
_APP_UNMUTE = re.compile(rf"unmute {_APP}")
_PLAYING = re.compile(
    r"whats playing|what is playing|(?:which|what) apps? (?:is|are) (?:playing|making sound)"
)
APP_STEP = 20
_OPEN = re.compile(r"(?:open|launch|start) (?P<app>.+)")

BRIGHTNESS_STEP = 20
HELP = (
    "I can run your own commands, set timers and reminders, take notes, do quick maths, change "
    "the volume and the brightness, open apps and websites, play things on YouTube, type what "
    "you dictate, take screenshots, and ask Claude about everything else."
)


def stop_request(text: str, loose: bool = False) -> str:
    """Being told to stop: "pause_listening" ("pause listening": asked first), "stop_listening"
    ("you can stop listening now": the conversation is over, and a watch too), "stop" ("shut
    up", "you can stop now": the conversation is over) or "" for anything else.

    All of what was said must be that, give or take an "uh okay", "please" or the name. With
    `loose` (said over a reply, or right after one without the wake word, where people in the
    room talk too) it's enough that one sentence of it is, or that it says "stop listening" or
    "shut up" anywhere: "Yeah, just shut up, shut up, I told you to shut up."
    """
    words = normalize(text)
    if not words:
        return ""
    if _PAUSE_LISTENING.fullmatch(words) or (loose and _PAUSE_LISTENING_IN.search(words)):
        return "pause_listening"
    if _STOP_LISTENING.fullmatch(words) or (loose and _STOP_LISTENING_IN.search(words)):
        return "stop_listening"
    if _ends_with_stop_listening(text):
        return "stop_listening"
    if _told_to_stop(words):
        return "stop"
    if loose:
        if _STOP_IN.search(words):
            return "stop"
        parts = [p for p in (normalize(part) for part in re.split(r"[.,!?;:]+", text)) if p]
        # "Okay. Thank you. Stop.": but not "Stop, what about tomorrow?" (that asks something)
        if any(_told_to_stop(p) for p in parts) and all(_says_nothing_more(p) for p in parts):
            return "stop"
    return ""


# While Abdoh watches the screen: "stop looking at the screen", "you can stop watching me",
# "end the session", "that's enough watching", "I'm done, no need to keep checking". What is
# stopped must be the watching itself: "I'm done, check my answer" and "stop the video and watch
# this" ask for something. Other wordings are the AI's to understand (ACTION watch: off).
_WATCH_TARGET = (
    r"(?:(?:looking|watching|checking|monitoring|observing)"
    # ... and after it nothing, or only who or what is watched: not "checking my spelling"
    r"(?=$| (?:me|at me|(?:at )?(?:the|my) screen|what (?:im|i am) doing|now|please|thanks"
    r"|thank you|ok|okay|and|then|anymore|any more|for (?:now|today|tonight|a bit))\b)"
    r"|(?:the|this) session|screen ?shar(?:e|ing)|the watch(?=$| (?:now|please|thanks)\b))"
)
_STOP_WATCHING = re.compile(
    rf"{_NOT_NEGATED}\b(?:stop|end|quit|finish|cancel|close|enough|no more|no need to"
    rf"|dont need to|done)\b(?: \w+){{0,3}} {_WATCH_TARGET}\b"
)
_ASKS = re.compile(
    r"^(?:how|what|whats|why|where|which|when|who|is|are|does|do|did|can i|should i|could i)\b"
)


def stop_watching(text: str) -> bool:
    """While Abdoh watches the screen: told to stop the whole watch, in any words ("okay, you
    can stop looking at the screen", "end the session"). Not a question about stopping
    something on the screen ("how do I stop the screen from dimming?")."""
    words = normalize(text)
    if not words or len(words.split()) > 14 or _ASKS.match(words):
        return False
    return bool(_STOP_WATCHING.search(words))


_CONTROL_DEVICE = r"(?:my |the )?(?:laptop|computer|pc|screen|desktop|mouse|keyboard)"
_START_CONTROL = re.compile(
    r"^(?:(?:uh|um|umm|er|well|so|yo|please|okay|ok|alright|all right|hey|now|just|"
    r"go ahead and|lets|i want you to|can you|could you) )*"
    r"(?:"
    rf"(?:start )?controll?ing {_CONTROL_DEVICE}"
    rf"|control {_CONTROL_DEVICE}"
    rf"|take control(?: of {_CONTROL_DEVICE})?"
    r"|(?:turn on|enable|start|enter|activate) control mode"
    r"|turn control mode(?: back)? on"
    r"|control mode(?: back)?(?: on)?"
    r")(?: for me| again| right now| now| please| thanks| thank you)*$"
)
_STOP_CONTROL = re.compile(
    rf"{_NOT_NEGATED}\b(?:stop|end|quit|exit|leave|cancel|close|turn off|disable|enough|no more"
    r"|done)\b(?: \w+){0,3} "
    # not "close the Control Panel" or "cancel my remote control"
    r"(?:(?<!remote )controll?(?:ing)?(?! (?:panel|cent(?:er|re)))|control mode"
    r"|using (?:my |the )?(?:mouse|keyboard|laptop|computer|screen))"
    r"\b|\bcontrol mode off\b"
)


def start_control(text: str) -> bool:
    """Turn live Control Mode on ("control my laptop", "turn on control mode", "take control
    of my screen"): instant local switch, no AI wait."""
    words = normalize(text)
    if not words or len(words.split()) > 11 or _ASKS.match(words):
        return False
    return bool(_START_CONTROL.fullmatch(words))


def stop_control(text: str) -> bool:
    """While Control Mode is on: told to stop controlling ("stop controlling", "turn off control
    mode", "you can stop using my mouse")."""
    words = normalize(text)
    if not words or len(words.split()) > 14 or _ASKS.match(words):
        return False
    return bool(_STOP_CONTROL.search(words))


# "Play the video and stop controlling": where one thing asked ends and the next begins.
_AND_THEN = re.compile(r"((?:[.,;!?]+\s*|\s+)(?:and then|and|then)\s+|[.;!?]+\s+|,\s+)", re.I)
_ASKS_FOR = re.compile(
    r"(?:(?:please|also|just|now|can you|could you|would you|i want you to) )*"
    rf"(?:{_REQUEST_START.pattern}|(?:click|press|scroll|write|save|look|check|explain|switch)\b)"
)


def besides_stopping(text: str, stops: Callable[[str], bool]) -> str:
    """What else was asked along with being told to stop watching or controlling ("" when
    nothing was): `text` without the parts `stops` is true of."""
    pieces = _AND_THEN.split(text.strip())
    parts, joins = pieces[::2], ["", *pieces[1::2]]
    kept = [(join, part) for join, part in zip(joins, parts, strict=True) if not stops(part)]
    if len(kept) == len(parts):  # the words to stop are spread over the parts: only that
        return ""
    if not any(_ASKS_FOR.match(normalize(part)) for _, part in kept):
        return ""  # "okay, thanks, stop watching"
    return "".join([kept[0][1], *(join + part for join, part in kept[1:])]).strip(" ,")


_KEEP_GOING = re.compile(
    r"^(?:(?:no|hey|dude|bro|come on|please|just|why are you stopping|dont stop|do not stop) )*"
    r"(?:continue|keep going|keep continuing|keep typing|keep doing it|go on|dont stop|do not stop)"
    r"(?: please| now| doing it)*$"
)


def is_keep_going(text: str) -> bool:
    """Pure encouragement ("continue", "why are you stopping, continue!", "don't stop") while
    Abdoh is already running a multi-round control loop: keep going instead of aborting."""
    words = normalize(text)
    return bool(words and _KEEP_GOING.fullmatch(words))


def start_request(text: str) -> bool:
    """ "Start listening" (after "stop listening"), in any words."""
    return bool(_START_LISTENING.fullmatch(normalize(text)))


def _ends_with_stop_listening(text: str) -> bool:
    """ "Oh, okay, uh it's good, stop listening.": the last sentence is all "stop listening",
    and the ones before only close the conversation (a few words, asking nothing)."""
    if "?" in text:
        return False
    parts = [p for p in (normalize(part) for part in re.split(r"[.,!;:]+", text)) if p]
    if len(parts) < 2 or not _STOP_LISTENING.fullmatch(parts[-1]):
        return False
    return all(len(p.split()) <= 4 and not _REQUEST_START.match(p) for p in parts[:-1])


def _told_to_stop(words: str) -> bool:
    return bool(_STOP.fullmatch(words) or _DISMISS.fullmatch(words))


def _says_nothing_more(words: str) -> bool:
    """A sentence that asks for nothing: "stop", "okay", "thanks", "um"."""
    return bool(
        _told_to_stop(words)
        or _FILLER.fullmatch(words)
        or _BACKCHANNEL.fullmatch(words)
        or _DONE.fullmatch(words)
        or _HUSH.fullmatch(words)
    )


def interruption_kind(text: str) -> str:
    """What you said while Abdoh was talking: "nothing" (no words, "um", a laugh),
    "backchannel" ("okay", "right": Abdoh goes on), "stop" ("wait", "thanks", "shut up": it
    goes quiet), "stop_listening" (it goes quiet and doesn't listen for more; "pause listening"
    is a "request": Abdoh asks whether to pause), "fragment" (a word or
    two that ask nothing: "well", "do you", most likely someone else in the room or Abdoh's
    own echo) or "request" (anything else: it stops and does that instead)."""
    words = normalize(text)
    if not words or _FILLER.fullmatch(words):
        return "nothing"
    told = stop_request(text, loose=True)
    if told == "stop_listening":
        return told
    if told == "pause_listening":
        return "request"  # it stops, and asks whether to pause
    if _BACKCHANNEL.fullmatch(words):
        return "backchannel"
    if told or _DONE.fullmatch(words) or _HUSH.fullmatch(words):
        return "stop"
    if len(words.split()) <= 2 and not _REQUEST_START.match(words):
        return "fragment"
    return "request"


def spoken_number(text: str) -> int | None:
    """'75', 'seventy five' or 'twenty percent' -> 75 (or 20)."""
    text = re.sub(r"\s*percent$", "", text.strip())
    if text.isdigit():
        return int(text)
    total = 0
    for word in text.split():
        if word not in _NUMBERS or word in ("a", "an"):
            return None
        total += _NUMBERS[word]
    return total if text.strip() else None


_YOURS = {"i am": "you are", "i was": "you were", "i'm": "you're", "im": "you're", "i": "you",
          "i've": "you've", "i'll": "you'll", "i'd": "you'd", "my": "your", "mine": "yours",
          "myself": "yourself", "me": "you"}  # fmt: skip
_MINE = re.compile(rf"(?<![\w'’])(?:{'|'.join(sorted(_YOURS, key=len, reverse=True))})(?![\w'’])")


def _yours(text: str) -> str:
    """'call my mother' -> 'call your mother' (for saying a reminder back)."""
    low = text.lower().replace("’", "'")
    if len(low) != len(text):
        return text
    parts, at = [], 0
    for found in _MINE.finditer(low):
        parts += [text[at : found.start()], _YOURS[found[0]]]
        at = found.end()
    return "".join([*parts, text[at:]])


_DAY = r"(?:day|morning|afternoon|evening|night|week|weekday|weekend|month|year)"
REPEATED = re.compile(  # more than once: a routine's work
    r"\b(?:every|each) (?:(?:other|second|single|few|\d+|two|three|four|five|ten|half(?: an)?) )?"
    rf"(?:{_DAY}|hour|minute|second|{'|'.join(WEEKDAYS)})s?\b"
    r"|\b(?:daily|weekly|monthly|hourly|nightly|yearly|weekdays|weekends)\b"
    rf"|\b(?:{'|'.join(WEEKDAYS)})s\b"
)
_PLEASE = re.compile(r"[\s,]+(?:please|thanks|thank you|okay|ok)$|^(?:please|also)[\s,]+", re.I)
_AT_START = re.compile(rf"(?:(?:at|on|around|about|by) )?({TIMES})(?=,| |$)")
_AT_END = re.compile(rf"(?:^|(?<=[ ,]))({TIMES})$")
_LOOSE_DAY = re.compile(
    r"\b(?:tomorrow|tonight|today|this (?:morning|afternoon|evening))\b(?!['’])"
)
_OF_THE_TASK = re.compile(  # "food for tomorrow", "the news of today": not the reminder's day
    r"\b(?:for|about|until|till|by|of|from|before|after|since|than|and|or|with)$"
)
_ROUGHLY = re.compile(r"\s(?:around|about|approximately|exactly|like)$")  # "around 5 pm"
_MORE_TIME = re.compile(  # "tomorrow after lunch", "at 5 or 6": more than the clock says
    r"[\s,]*(?:after|before|when|while|around|during|until|till|by|between|once|if|from|first"
    r"|early|late|sometime|or|and|at|on|in|as|right)\b"
)
_JOINT = re.compile(r"^[\s,]*(?:(?P<joint>to|that|about)\b)?[\s,]*", re.I)
_NO_TASK = re.compile(  # it needs what was said before
    r"(?:again|this|that|it|them|(?:to )?do (?:it|this|that)|later|then|something|of it)?", re.I
)
_ITS_TIME = re.compile(  # "that the meeting is at 5": its time, not when to say it
    r"\b(?:is|are|was|starts?|begins?|ends?|opens?|closes?|leaves?|arrives?|lands?)$", re.I
)


def _length_at(low: str) -> tuple[int, int, tuple[float, str]] | None:
    """A length the reminder starts or ends with ("in 20 minutes to ...", "... an hour from
    now"): (start, end, the length)."""
    for stop in sorted({m.start() for m in re.finditer(r",| (?:to|that|about) |$", low)}):
        said = low[:stop]
        if not said.endswith(" from now") and not said.startswith(("in ", "after ")):
            continue
        if length := parse_duration(said, only=True):
            return 0, stop, length
    begin = r"\b(?:in|after) " if not low.endswith(" from now") else r"(?<!\S)(?=\S)"
    for found in re.finditer(begin, low):
        if length := parse_duration(low[found.start() :], only=True):
            return found.start(), len(low), length
    return None


def _times_in(rest: str, low: str, now: datetime) -> tuple[datetime, str] | None:
    """(when, what is left) for a reminder that starts or ends with a time of the day: "at 5 to
    call Bob about the meeting at 6", "tomorrow to take out the bins at 8"."""
    head = _AT_START.match(low)
    tail = _AT_END.search(low, head.end() if head else 0)
    said = tail[1] if tail else ""
    clock, day = bool(re.search(CLOCK, said)), bool(_LOOSE_DAY.search(said))
    end = tail.start() if tail else 0  # where the task ends when the time is at the end
    roughly = _ROUGHLY.search(low[:end].rstrip()) if re.match(CLOCK, said) else None
    if roughly:
        end = roughly.start()
    elif tail and _OF_THE_TASK.search(low[:end].rstrip(" ,")):
        tail = None
    if head is None:
        if tail is None:
            return None
        left = rest[:end]
        loose = None if day else _LOOSE_DAY.search(low[:end])
        if loose and not _OF_THE_TASK.search(low[: loose.start()].rstrip(" ,")):
            said = f"{loose[0]} {said}"
            left = f"{left[: loose.start()]} {left[loose.end() :]}"
    else:
        left, first = rest[head.end() :], head[1]
        if _MORE_TIME.match(left.lower()):
            return None
        if tail and clock and not day and not re.search(CLOCK, first):  # "tomorrow to ... at 8"
            said, left = f"{first} {said}", rest[head.end() : end]
        elif tail and day and not clock and not _LOOSE_DAY.search(first):  # "at 8 to ... tomorrow"
            said, left = f"{said} {first}", rest[head.end() : end]
        else:
            said = first
    when = parse_clock(said, now)
    return (when, left) if when else None


def _reminder(rest: str, now: datetime) -> tuple[datetime, str, str, str] | None:
    """parse_reminder, and the word in front of what it's for: to, that or about."""
    rest = " ".join(rest.strip().strip(".!?").split())
    rest = _PLEASE.sub("", _PLEASE.sub("", rest))
    low = rest.lower()
    if len(low) != len(rest) or REPEATED.search(low):
        return None
    length = _length_at(low)
    if length:
        start, end, (seconds, label) = length
        when, said = now + timedelta(seconds=seconds), f"in {spoken_length(label)}"
        left = rest[end:] if start == 0 else rest[:start]
    else:
        head, day = _AT_START.match(low), find_day(low, now)
        if head and day:  # "at 5 to call Bob": a day right after the time, or at the end, is its
            follows = not low[head.end() : day[1]].strip(" ,")
            if _LOOSE_DAY.search(head[1]):
                if follows:  # "tomorrow, December 24"
                    return None
                day = None
            elif not follows and day[2] < len(low):
                day = None
        found = _on_a_day(rest, low, now) if day else _times_in(rest, low, now)
        if found is None:
            return None
        when, left = found
        said = _at(when, now)
    what = _JOINT.sub("", re.sub(r"\b(?:uh|um|erm|er)\b,?", " ", left, flags=re.I))
    joint = (_JOINT.match(" ".join(left.split()))["joint"] or "to").lower()
    what = " ".join(what.split()).strip(" ,")
    if _NO_TASK.fullmatch(what) or (joint != "to" and _ITS_TIME.search(what)):
        return None
    return when, what, said, joint


def parse_reminder(rest: str, now: datetime | None = None) -> tuple[datetime, str, str] | None:
    """What follows "remind me": (when, what, how to say when), or None if it can't be read.

    'to call mom in 20 minutes', 'in an hour to stretch', 'at 5:30 pm to leave',
    'to take out the bins tomorrow at 8', 'this evening to water the plants'.
    """
    found = _reminder(rest, now or datetime.now())
    return found[:3] if found else None


def _on_a_day(rest: str, low: str, now: datetime) -> tuple[datetime, str] | None:
    """A reminder for a day ("on December 17 at 10 to call my sister", "to pay rent on the
    first of January", "2026-12-17 10:00, to call"): (when, what is left), or None."""
    found = find_day(low, now)
    if found is None:
        return None
    day, start, end = found
    part = re.match(r" (morning|afternoon|evening|night)\b", low[end:])  # "Friday evening"
    end += part.end() if part else 0
    left = f"{low[:start]} {' ' * (end - start)} {low[end:]}"  # same places, the day blanked
    when, spans = time_on(day, left, part[1] if part else "")
    keep = [True] * len(left)
    for a, b in [(start + 1, end + 1), *spans]:  # +1: the space put in front above
        for i in range(a, b):
            keep[i] = False
    original = f"{rest[:start]} {' ' * (end - start)} {rest[end:]}"
    what = "".join(c if k else " " for c, k in zip(original, keep, strict=True))
    what = " ".join(what.split()).strip(" ,")
    what = re.sub(r"^(?:(?:on|at)\s+)+", "", what, flags=re.I)
    what = re.sub(r"(?:\s+(?:on|at|,))+$", "", what, flags=re.I).strip(" ,")
    return (when, what) if when > now else None


def _at(when: datetime, now: datetime) -> str:
    text = clock_text(when, now)
    return text if text.startswith(("tomorrow", "on ", when.strftime("%A"))) else f"at {text}"


class LocalSkills:
    def __init__(self, computer, last_reply=lambda: "", allow_power=lambda: True):
        from abdoh.system_skills import SystemSkills

        self.computer = computer
        self._last_reply = last_reply  # what Abdoh said last, for "repeat that"
        self.system = SystemSkills(computer, allow_power, last_reply)

    def handle(self, request: str, original: str = "") -> str | None:
        """The reply ("" = done quietly) if this is a local skill, or None to let Claude try.

        `request` is normalized text (lowercase, no punctuation, wake words removed);
        `original` is the same request as it was said (for notes, typing and sums).
        """
        request = strip_leading_fillers(request)
        request = _POLITE.sub("", request).strip()
        request = strip_leading_fillers(request)
        original = strip_leading_fillers_raw((original or request).strip())
        try:
            reply = self._handle(request, original)
        except ActionError as e:
            return str(e)
        quiet = _DONE.fullmatch(request) or _DISMISS.fullmatch(request)
        if reply == "" and not isinstance(reply, Done) and not quiet:
            return Done("")  # did something quietly (a media key, a window): the done sound
        return reply

    def _handle(self, request: str, original: str) -> str | None:
        computer = self.computer
        answer = self.system.answer(request)  # "yes" to "Shut down the computer?"
        if answer is not None:
            return answer
        if _DONE.fullmatch(request):
            return ""
        if _DISMISS.fullmatch(request):
            log.info("Told to be quiet: back to waiting for the wake word")
            return ""
        if _REPEAT.fullmatch(request):
            return self._last_reply() or "I haven't said anything yet."
        if _HELP.fullmatch(request):
            return HELP
        for handler in (
            self._sound,
            self._screen,
            self._time_and_reminders,
            self._writing,
            self._app_sound,
        ):
            reply = handler(request, original)
            if reply is not None:
                return reply
        for key, pattern in _MEDIA_PATTERNS.items():
            if pattern.fullmatch(request):
                computer.media(key)
                return ""
        for action, pattern in _WINDOW_PATTERNS.items():
            if pattern.fullmatch(request):
                computer.window(action)
                return ""
        if _LOCK.fullmatch(request):
            computer.lock()
            return ""
        reply = self.system.handle(request, original)
        if reply is not None:
            return reply
        reply = self._lamps(request)
        if reply is not None:
            return reply
        found = _OPEN.fullmatch(request)
        if found:
            candidate = found.group("app")
            if len(candidate.split()) <= 5:
                finder = getattr(computer.apps, "find_cached", computer.apps.find)
                if finder(candidate):
                    return Done(f"Opening {computer.open_app(candidate)}.")
        return None

    def _sound(self, request: str, original: str) -> str | None:
        computer = self.computer
        if _UNMUTE.fullmatch(request):
            computer.set_muted(False)
            return ""
        if _MUTE.fullmatch(request):
            computer.set_muted(True)
            return ""
        if _VOLUME_MAX.fullmatch(request):
            return Done(f"Volume at {computer.set_volume(100)} percent.")
        if _ASK_VOLUME.fullmatch(request):
            return f"The volume is at {computer.volume()} percent."
        found = _VOLUME.fullmatch(request)
        level = spoken_number(found["level"]) if found else None
        if level is not None and level <= 100:
            return Done(f"Volume at {computer.set_volume(level)} percent.")
        return None

    def _lamps(self, request: str) -> str | None:
        """Your smart lamps (abdoh/lights.py): "turn off the lamp", "lights blue", "dim the desk
        lamp to 30 percent", "make the light warm". Only once you have lamps; anything it can't
        read is left for Claude."""
        from abdoh.lights import setting

        lamps = getattr(self.computer, "lamps", None)
        known = lamps.all() if lamps is not None else []
        if not known:
            return None
        names = {lamp.name.lower() for lamp in known} | set(_LAMP_WORDS)
        longest_first = sorted(names, key=len, reverse=True)  # "desk lamp" before "lamp"
        said = next((n for n in longest_first if re.search(rf"\b{re.escape(n)}\b", request)), None)
        if said is None:
            return None
        how = re.sub(rf"\b{re.escape(said)}\b", " ", request, count=1)
        how = " ".join(_LAMP_FILLER.sub(" ", how).split())
        if re.fullmatch(r"(?:(?:dim|dimmer|bright|brighter) )?\d{1,3}", how):
            how += "%"  # "dim the lamp to 30", "desk lamp 50"
        elif request.startswith("dim") and not how:
            how = "dim"
        try:
            setting(how, strict=True)  # all of it: "the light in the ocean film" isn't one
        except ActionError:
            return None  # "what colour is the lamp": a question for Claude
        names_set = lamps.set("all" if said in _LAMP_WORDS else said, how)
        return Done(f"{' and '.join(names_set)}: {how}.")

    def _app_sound(self, request: str, original: str) -> str | None:
        """One app's volume. Only for apps in the volume mixer: anything else ("turn the
        lights down") is left for your commands or Claude."""
        computer = self.computer
        if not hasattr(computer, "find_app_audio"):
            return None
        if _PLAYING.fullmatch(request):
            playing = computer.playing_apps()
            if not playing:
                return "Nothing is playing right now."
            return f"Playing now: {', '.join(playing)}."
        found = _APP_SET.fullmatch(request)
        if found:
            level = spoken_number(found["level"])
            if level is not None and level <= 100 and computer.find_app_audio(found["app"]):
                name = computer.set_app_volume(found["app"], level)
                return Done(f"{name} at {level} percent.")
            return None
        for patterns, step in ((_APP_DOWN, -APP_STEP), (_APP_UP, APP_STEP)):
            for pattern in patterns:
                found = pattern.fullmatch(request)
                if found and computer.find_app_audio(found["app"]):
                    name, level = computer.change_app_volume(found["app"], step)
                    return Done(f"{name} at {level} percent.")
        for pattern, muted in ((_APP_MUTE, True), (_APP_UNMUTE, False)):
            found = pattern.fullmatch(request)
            if found and computer.find_app_audio(found["app"]):
                name = computer.mute_app(found["app"], muted)
                return Done(f"{name} {'muted' if muted else 'unmuted'}.")
        return None

    def _screen(self, request: str, original: str) -> str | None:
        computer = self.computer
        found = _BRIGHTNESS.fullmatch(request)
        level = spoken_number(found["level"]) if found else None
        if level is not None and level <= 100:
            return Done(f"Brightness at {computer.set_brightness(level)} percent.")
        if _BRIGHTER.fullmatch(request):
            computer.set_brightness(min(100, computer.brightness() + BRIGHTNESS_STEP))
            return ""
        if _DIMMER.fullmatch(request):
            computer.set_brightness(max(0, computer.brightness() - BRIGHTNESS_STEP))
            return ""
        if _SCREENSHOT.fullmatch(request):
            path = computer.screenshot()
            return Done(f"Saved a screenshot in your {path.parent.name} folder.")
        if _BATTERY.fullmatch(request):
            state = computer.battery()
            if state is None:
                return "This computer doesn't have a battery."
            percent, plugged = state
            return f"The battery is at {percent} percent{' and charging' if plugged else ''}."
        return None

    def _time_and_reminders(self, request: str, original: str) -> str | None:
        computer = self.computer
        now = getattr(computer, "now", datetime.now)()
        wake = getattr(computer, "wake", None)  # wake-up calls (wakeup_calls.WakeCalls)
        if wake is not None and (told := wake.request(request, original)) is not None:
            return told
        if _TIME.fullmatch(request):
            return f"It's {clock_text(now, now)}."
        if _DATE.fullmatch(request):
            return f"It's {now:%A}, {now:%B} {now.day}."
        if _CANCEL_TIMER.search(request):
            return self._cancel_timers(request)
        if (told := self._timers_left(request)) is not None:
            return told
        if (told := self._longer_timer(request)) is not None:
            return Done(told)
        if _TIMER.search(request) and parse_duration(request):
            if re.match(rf"(?:{_NOT_A_NEW_TIMER.pattern})\b", request):
                return None  # the AI is told which timers are running
            reply = computer.timer(request)
            return Done(reply) if reply.startswith("Okay,") else reply
        found = _CANCEL_REMINDERS.fullmatch(request)
        if found:
            pending = computer.reminders.pending()
            if len(pending) > 1 and not (found["all"] or found["many"]):
                return f"{self._listed(pending, now)} Which one? Or cancel all my reminders."
            count = computer.reminders.cancel_all()
            return Done("Your reminders are cancelled.") if count else "You have no reminders."
        if _LIST_REMINDERS.fullmatch(request):
            pending = computer.reminders.pending()
            return self._listed(pending, now) if pending else "You have no reminders."
        found = _CANCEL_ONE_REMINDER.fullmatch(request)
        if found:
            return self._cancel_reminder(f"{found['before']} {found['after']}", now)
        if (told := self._snooze(request, now)) is not None:
            return told
        found = _REMIND.search(original)
        if found:
            rest, on = keeps_on(found["rest"]) if wake is not None else (found["rest"], False)
            parsed = _reminder(_AGAIN.sub("", rest), now)
            if parsed is None:
                return None  # Claude can work out what was meant (and use its remind action)
            when, what, said, joint = parsed
            if on:  # "... and don't let go": it calls until you answer
                try:
                    return wake.reminder(when, _yours(what))
                except WakeUpError as e:
                    return str(e)
            computer.reminders.add(when, _yours(what))
            return Done(f"Okay, I'll remind you {joint} {_yours(what)} {said}.")
        return None

    def _snooze(self, request: str, now: datetime) -> str | None:
        """What rang last rings again: 10 minutes later, or when you say. None: that isn't what
        was asked ("remind me again" with nothing that rang: the AI knows what you talked of)."""
        found = _SNOOZE.fullmatch(request)
        more = _ANOTHER_FEW.fullmatch(request) if not found else None
        if not found and not more:
            return None
        rang = self.computer.rang(120 if more else 3600)
        if rang is None:
            return "There's nothing to snooze." if request.startswith("snooze") else None
        when = _EXTRA.sub(" ", more["more"] if more else _UNTIL.sub("", found["when"]))
        when = " ".join(when.split()) or SNOOZE
        length = parse_duration(when, only=True)
        if rang["kind"] == "timer" and length:
            return Done(self.computer.timer(length[1]))
        if length:
            when = f"in {spoken_length(length[1])}"
        elif more:
            return None
        elif not re.match(r"(?:at|on|this|tomorrow|tonight)\b", when):
            when = f"at {when}"
        parsed = parse_reminder(f"{when}, to ring", now)
        if parsed is None or parsed[1] != "ring":
            return None
        self.computer.reminders.add(parsed[0], rang["text"])
        return Done(f"Okay, again {parsed[2]}: {rang['text']}.")

    @staticmethod
    def _listed(pending: list[tuple[datetime, str]], now: datetime) -> str:
        said = [f"{text}, {_at(when, now)}" for when, text in pending[:5]]
        return f"You have {len(pending)}: " + "; ".join(said) + "."

    def _timers_left(self, request: str) -> str | None:
        """How long the timers still have ("how long is left on my 10 minute timer?"). None:
        that isn't what was asked, or it names a timer in another way (the AI answers)."""
        if _ASK_LEFT.fullmatch(request):
            timers = getattr(self.computer, "timers", None)
            return timers.left() if timers is not None and timers.items() else None
        for pattern in _ASK_TIMERS:
            if found := pattern.fullmatch(request):
                which = (found.groupdict().get("which") or "").strip()
                length = parse_duration(which, only=True) if which else None
                if which and not length:
                    return None
                return self.computer.timers.left(length[1] if length else "")
        return None

    def _longer_timer(self, request: str) -> str | None:
        """ "Add 5 minutes to the (10 minute) timer". None: not that, or it isn't clear."""
        for pattern in _LONGER_TIMER:
            if found := pattern.fullmatch(request):
                more = " ".join(_EXTRA.sub(" ", found["more"]).split())
                which = (found["which"] or "").strip()
                length = parse_duration(which, only=True) if which else None
                if not parse_duration(more, only=True) or (which and not length):
                    return None
                return self.computer.timers.longer(more, length[1] if length else "")
        return None

    def _cancel_timers(self, request: str) -> str | None:
        """Every timer, or the one that was named ("the 10 minute timer")."""
        timers = self.computer.timers
        one = _CANCEL_ONE_TIMER.fullmatch(request)
        length = parse_duration(one["which"], only=True) if one else None
        if length:
            return Done(timers.cancel_one(length[1]))
        new = _AND_A_NEW_ONE.search(request)
        if new and not parse_duration(new["new"]):
            return None  # "cancel the timer and start the music"
        reply = timers.cancel_all()
        if new:
            return Done(self.computer.timer(new["new"].strip()))
        return Done(reply) if reply != NO_TIMER else reply

    def _cancel_reminder(self, words: str, now: datetime) -> str | None:
        """The one reminder these words fit: "the dentist reminder", "the reminder to call mom",
        "the reminder at 5". None: none, or more than one (the AI asks)."""
        said = " ".join(words.split())
        time = _AT_END.search(said)
        at = parse_clock(time[1], now) if time else None
        wanted = set((said[: time.start()] if at else said).split()) - _SMALL_WORDS
        reminders = self.computer.reminders
        found = reminders.matching(wanted, at) if wanted or at else []
        if len(found) != 1:
            return None
        reminders.cancel(found[0]["id"])
        when = datetime.fromtimestamp(found[0]["at"])
        return Done(f"The reminder {_at(when, now)} is cancelled: {found[0]['text']}.")

    def _writing(self, request: str, original: str) -> str | None:
        computer = self.computer
        if _READ_NOTES.fullmatch(request):
            notes = computer.notes.recent()
            if not notes:
                return "You have no notes."
            return "Your latest notes: " + "; ".join(n.rstrip(".") for n in notes) + "."
        if _OPEN_NOTES.fullmatch(request):
            computer.open_notes()
            return ""
        found = _NOTE.match(original)
        if found:
            computer.notes.add(found["text"].strip())
            return Done("Noted.")
        found = _TYPE.match(original)
        if found:
            computer.type_text(found["text"].strip())
            return ""
        return calculate(original)
