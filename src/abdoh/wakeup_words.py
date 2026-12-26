"""The words of wake-up calls (ABDOH_EPIC_26.md, story 344B): what you say to set one ("wake me at
7 every weekday"), what the AI writes (`ACTION wake_up: ...`), and what your answer to a ringing
call means, in each language Abdoh listens to."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from abdoh.commands.matcher import normalize
from abdoh.wakeup import MUSIC, NAME, RING, SING, SNOOZE_MINUTES, WakeUpError

# ----- your answer to the call -----

# Said alone, or at the start or the end of a few words ("okay I'm up now").
_UP = (
    "im up", "i am up", "im awake", "i am awake", "im already up", "im already awake",
    "im out of bed", "stop", "stop calling", "stop it", "stop ringing", "turn it off",
    "im getting up", "i got up", "i woke up", "im standing", "stop calling me", "thats enough",
    "i want you to stop", "i told you to stop", "leave me alone", "shut up", "be quiet",
    "go away", "knock it off", "ich bin wach", "bin wach", "ich bin auf", "ich bin aufgestanden",
    "ich stehe auf", "stopp", "hör auf", "je suis réveillé",
    "je suis réveillée", "je suis debout", "je me lève", "arrête", "estoy despierto",
    "estoy despierta", "ya estoy despierto", "ya estoy despierta", "estoy levantado",
    "estoy levantada", "ya me levanté", "para ya", "sono sveglio", "sono sveglia",
    "sono in piedi", "mi sono alzato", "mi sono alzata", "fermati", "basta", "estou acordado",
    "estou acordada", "já acordei", "já levantei", "uyandım", "uyanığım", "kalktım",
    "ayaktayım", "dur artık", "ik ben wakker", "ben wakker", "ik ben op", "hou op",
    "я проснулся", "я проснулась", "я встал", "я встала", "проснулся", "проснулась", "стоп",
    "хватит", "saya sudah bangun", "sudah bangun", "aku sudah bangun", "berhenti", "أنا صاحي",
    "انا صاحي", "أنا صاحية", "انا صاحية", "صحيت", "أنا مستيقظ", "انا مستيقظ", "أنا مستيقظة",
    "استيقظت", "قمت", "أنا قمت", "انا قمت", "توقف", "خلاص صحيت", "وقف", "میں جاگ گیا",
    "میں جاگ گئی", "میں اٹھ گیا", "میں اٹھ گئی", "جاگ گیا", "اٹھ گیا", "मैं जाग गया",
    "मैं जाग गई", "मैं उठ गया", "मैं उठ गई", "जाग गया", "उठ गया", "我醒了", "我起来了",
    "我起床了", "醒了", "起来了", "停", "起きた", "起きたよ", "起きました", "起きてる",
    "起きています", "止めて", "ストップ", "일어났어", "일어났어요", "깼어", "깼어요", "그만",
)  # fmt: skip
# These only alone: "good enough" isn't an answer.
_UP_ALONE = ("enough", "quiet", "silence", "cancel", "genug", "ruhe", "assez", "ya basta")
# What asks for quiet says less than "I'm up": the television says it too, and in "ten more
# minutes, stop it" it's the minutes that count.
_ONLY_STOPS = ("stop it", "turn it off", "shut up", "be quiet", "go away", "knock it off",
               "thats enough", "leave me alone", "hör auf", "hou op", "para ya")  # fmt: skip
_YES = (
    "yes", "yeah", "yep", "yes i am", "i am", "ja", "oui", "sí", "si", "sì", "sim", "evet",
    "да", "ya", "نعم", "أيوه", "ايوه", "أيوا", "جی", "ہاں", "हाँ", "हां", "是", "是的",
    "はい", "うん", "네", "응",
)  # fmt: skip
_NOT_UP = (
    "no", "nope", "not yet", "im not up", "im not awake", "nein", "noch nicht", "non",
    "pas encore", "todavía no", "non ancora", "não", "ainda não", "hayır", "nee", "nog niet",
    "нет", "ещё нет", "belum", "لا", "لسه", "نہیں", "नहीं", "还没", "まだ", "아니", "아직",
)  # fmt: skip
_LATER = (
    "snooze", "let me sleep", "later", "more minutes", "more minute", "minutes more",
    "minute more", "a few more minutes", "five more", "ten more", "a bit longer",
    "a little longer", "noch ein bisschen", "schlummern", "später", "encore un peu",
    "plus tard", "un poco más", "más tarde", "ancora un po", "più tardi", "mais um pouco",
    "mais tarde", "biraz daha", "sonra", "nog even", "straks", "ещё немного", "позже",
    "sebentar lagi", "nanti", "شوي كمان", "كمان شوي", "بعد شوي", "لاحقا", "تھوڑی دیر",
    "थोड़ी देर", "再睡一会儿", "等一会儿", "もう少し", "あとで", "조금만 더", "나중에",
)  # fmt: skip
_DONE = (
    "done", "okay", "ok", "okay done", "got it", "i did", "i did it", "its done", "i took them",
    "i took it", "im on it", "finished", "im finished", "ive finished", "im done", "i am done",
    "erledigt", "fertig", "gemacht", "cest fait", "fait", "hecho",
    "listo", "fatto", "feito", "pronto", "tamam", "yaptım", "klaar", "gedaan", "готово",
    "сделано", "selesai", "تم", "خلص", "عملتها", "ہو گیا", "हो गया", "好了", "完成", "できた",
    "終わった", "했어", "다 했어",
)  # fmt: skip
# As normalize() leaves them (the marks of Hindi and Urdu go).
_MINUTES = (
    "minute minutes min mins minuten minuto minutos minuti dakika minuut минут минута минуту "
    "минуты menit دقائق دقايق دقيقة منٹ मिनट 分钟 分 분"
)
_MINUTE_WORD = f"(?:{'|'.join(normalize(w) for w in _MINUTES.split())})"
_AROUND = frozenset(
    "more another snooze for me give in just only call wake up back again wait a "
    "noch weitere encore otros "
    "mas más altri ancora mais daha nog meer ещё еще lagi sleep "
    "كمان بعد اور और 再 あと 더 後 후".split()
)
_NUMBERS = {
    1: "one eine un une uno una um bir een одну satu 一",
    2: "two zwei deux dos due dois iki twee две dua",
    3: "three drei trois tres tre três üç drie три tiga ثلاث",
    5: "five fünf cinq cinco cinque beş vijf пять lima خمس خمسة پانچ पांच पाँच 五 五 오",
    10: "ten zehn dix diez dieci dez on tien десять sepuluh عشر عشرة دس दस 十 십",
    15: "fifteen fünfzehn quinze quince quindici on-beş vijftien пятнадцать",
    20: "twenty zwanzig vingt veinte venti vinte yirmi twintig двадцать عشرين",
    30: "thirty dreißig trente treinta trenta trinta otuz dertig тридцать",
}  # fmt: skip
_NUMBER = {normalize(word): n for n, words in _NUMBERS.items() for word in words.split()}
_FILLER = re.compile(
    r"^(?:(?:okay|ok|yes|yeah|alright|all right|hey|abdoh|good morning|please|well|ja|oui|sí|si|"
    r"sim|evet|да|نعم|خلاص|طيب) )+"
    r"|(?: (?:now|already|abdoh|please|thanks|thank you|okay|ok|jetzt|schon|danke|merci|gracias|"
    r"grazie|obrigado|teşekkürler|dank je|спасибо|شكرا))+$"
)
MOST_WORDS = 8  # a longer sentence isn't an answer: it's the television
UP, LATER, NOT_UP, UNSURE = "up", "later", "not up", ""


def _said(phrases) -> tuple[str, ...]:
    return tuple(dict.fromkeys(p for p in (normalize(x) for x in phrases) if p))


_UP_SAID, _YES_SAID, _NOT_SAID, _LATER_SAID, _DONE_SAID, _ALONE_SAID, _STOPS_SAID = map(
    _said, (_UP, _YES, _NOT_UP, _LATER, _DONE, _UP_ALONE, _ONLY_STOPS)
)
_CLAUSES = re.compile(r"[.,;:!?…\n،؛؟。、，！？]+")
# "I'm up" is so short that it's often misheard ("On up now.").
_LIKE_UP = re.compile(r"(?:i|im|am|on|um|hm|aim|i am|ive|and) up(?: now| already)?")
_NOT = re.compile(r"\b(?:not|dont|never|nicht|pas|нет)\b")


def _minutes(core: str) -> float:
    """ "ten more minutes", "snooze for 20 minutes", "10分": how many. 0: those words aren't all
    about that ("five minutes ago, police...": the television)."""
    left, count = re.subn(rf"(?<![^\W\d]){_MINUTE_WORD}(?!\w)", " ", core)
    if not count:
        return 0
    number = 0.0
    for word in left.split():
        if word.isdigit() or word in _NUMBER:
            number = float(word) if word.isdigit() else float(_NUMBER[word])
        elif word not in _AROUND:
            return 0
    return number


def meant(text: str, asked: bool = False, task: bool = False) -> tuple[str, float]:
    """What an answer to the call means: (UP, 0), (LATER, minutes), (NOT_UP, 0) or (UNSURE, 0).
    `asked`: Abdoh just asked "Are you up?", so a plain yes counts too. `task`: it
    called for something else than getting up ("take your pills"): "done" ends it.

    Each part of it is looked at ("I said I'm up, stop calling me, and don't start again"): the
    last one that says something counts. In more than a few words only the plain ones do."""
    text = text.replace("’", "'")
    long = len(normalize(text).split()) > MOST_WORDS
    found: tuple[str, float] = (UNSURE, 0)
    for part in _CLAUSES.split(text):
        this, plain = _part(normalize(part), asked, task)
        if this[0] == UNSURE or (long and not plain):
            continue
        if this[0] == UP and not plain and found[0] == LATER:
            continue  # "ten more minutes, stop it"
        found = this
    if found[0] == UNSURE and not long:  # "yes, I am": only together
        found, _ = _part(normalize(text), asked, task)
    return found


def _part(said: str, asked: bool, task: bool) -> tuple[tuple[str, float], bool]:
    """What one part of an answer means, and whether it says so plainly: words that count in the
    middle of many others too ("stop" may be the television)."""
    if not said or len(said.split()) > MOST_WORDS:
        return (UNSURE, 0), False
    core = _FILLER.sub("", _FILLER.sub("", said)).strip()
    if any(said == p or core == p for p in _NOT_SAID):
        return (NOT_UP, 0), " " in core
    if minutes := _minutes(core):
        return (LATER, minutes), any(" " in p and p in core for p in _LATER_SAID)
    for p in _LATER_SAID:
        if core == p or (" " in p and (core.startswith(p) or core.endswith(p))):
            minutes = next((n for w in core.split() if (n := _NUMBER.get(w))), SNOOZE_MINUTES)
            return (LATER, minutes), " " in p
    if _LIKE_UP.fullmatch(core):
        return (UP, 0), core.startswith("i")
    few = len(core.split()) <= 3
    for p in _UP_SAID:
        # A single word only among a few: "stop that", not "he told them to stop".
        among = few or " " in p
        if core == p or (
            among and len(p) > 3 and (core.startswith(f"{p} ") or core.endswith(f" {p}"))
        ):
            before = "" if core.startswith(p) else core[: -len(p)]
            if _NOT.search(before):  # "don't stop calling"
                return (NOT_UP, 0), False
            return (UP, 0), " " in p and p not in _STOPS_SAID
    if core in _ALONE_SAID or (task and (said in _DONE_SAID or core in _DONE_SAID)):
        return (UP, 0), False
    if asked and (said in _YES_SAID or core in _YES_SAID):
        return (UP, 0), False
    return (UNSURE, 0), False


# ----- setting one -----

_DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
WEEKDAYS, WEEKEND, EVERY_DAY = [0, 1, 2, 3, 4], [5, 6], list(range(7))
_A_DAY = rf"(?:{'|'.join(_DAY_NAMES)})s?"
_DAYS = re.compile(
    rf"\b(?:(?:on )?(?:every |each )?(?P<week>weekdays?|work(?:ing)? ?days?|weekends?)"
    rf"|(?P<all>every ?day|each day|daily|every morning)"
    rf"|(?:every|each) (?P<some>{_A_DAY}(?:(?:,? and |, ?| ){_A_DAY})*)"
    rf"|(?:on )?(?P<many>(?:{'|'.join(_DAY_NAMES)})s(?:(?:,? and |, ?| ){_A_DAY})*))\b",
    re.I,
)
_ASKS = re.compile(
    r"^\s*(?:(?:can|could|will|would) you )?(?:please )?"
    r"(?:(?P<wake>wake me(?: up)?|(?:set|give me|make) (?:me )?an? wake[- ]?up(?: call)?(?: for)?)"
    r"|(?P<call>(?:keep calling|call) me))\b\s*(?P<rest>.*)$",
    re.I | re.S,
)
_UNTIL = re.compile(
    r",?\s*(?:\b(?:and|but) )?(?:please )?\b(?:"
    r"(?:keep (?:on )?(?:calling|ringing|going)(?: me)? )?(?:un)?til i(?:'?m|m)? "
    r"(?:am )?(?:really )?(?:up|awake|answer(?: it| you)?|pick(?: it)? up|get up|wake up"
    r"|say (?:so|i'?m up))"
    r"|(?:do ?n[o']?t|never) (?:stop|let go|give up|let me (?:off|go))"
    r"(?: (?:calling|ringing|until i(?:'?m| am)? (?:up|awake|answer|get up|pick up)))*"
    r"|keep (?:on )?(?:calling|ringing)(?: me)?)\b",
    re.I,
)
_NO_SNOOZE = re.compile(r",?\s*(?:\band )?\b(?:no|without(?: a)?) snooz(?:e|ing)\b", re.I)
_CHECK = re.compile(
    r",?\s*(?:\band )?\b(?:make sure (?:that )?i(?:'?m| am) (?:really )?(?:up|awake)"
    r"|check (?:on me |again )?(?:afterwards?|after five minutes"
    r"|(?:that|if) i(?:'?m| am) (?:up|awake)))\b",
    re.I,
)
_WHERE = re.compile(
    r",?\s*\b(?:only )?(?:on|over) (?:my |the )?(?P<where>phone|computer|laptop|pc)"
    r"(?P<both> and (?:my |the )?(?:phone|computer|laptop|pc))?(?: only)?\b",
    re.I,
)
_THEN = re.compile(r"(?:,| and| then)+ (?!(?:at|on|in)\b)(?P<then>\S.*)$", re.I)
_BARE_CLOCK = re.compile(r"\b(?:at )?(?P<h>[4-9]|1[01])(?::[0-5]\d)?\s*(?:o'?clock)?\s*$", re.I)
_NOTHING = re.compile(
    r"(?:no|nope|none|no(?:thing)? thanks?(?: you)?"
    r"|nothing(?: (?:else|at all|really|special|more))?"
    r"|i ?m (?:good|fine|okay|ok)|thats (?:all|it)|(?:just|only) (?:the|a) call"
    r"|just (?:ring|(?:wake|call) me(?: up)?))"
)
_NOTHING_AND = re.compile(r"nothing(?! (?:but|except|and|then)\b) ")  # without its commas
_NO_QUESTIONS = re.compile(
    r"\b(?:dont|do not|stop|no more|no|without|enough)(?: \w+){0,3}? (?:questions?|asking)\b"
)
_MY_NAME = re.compile(
    r"(?:(?:just|please|you can) )*(?:(?:call|say|use|by) (?:me )?(?:by )?)?my name"
    r"(?: please| sorry)*"
    r"|you (?:already )?(?:know|have) (?:it|that|my name)(?: already)?"
)
_CALLED = re.compile(
    r"(?:(?:please|just|you can) )*(?:call me|my name is|my names|i am|im|its|it is) (?P<name>.+)"
)
# How to wake you: "with music at 7", "by calling my name", "at full volume"
_FULL = re.compile(
    r",?\s*(?:\band )?\b(?:(?:at|on|with) )?(?:the )?(?:"
    r"(?:full|max(?:imum)?|highest|loudest)(?: possible)? volume|full blast"
    r"|as loud as (?:you can|possible|it goes)|(?:really |very )?loud(?:ly)?)\b",
    re.I,
)
_WAY = re.compile(
    r"(?:,|\band\b)?\s*\b(?:by|with) (?P<way>\S.*?)"
    r"(?=\s*(?:$|,|\band\b|\bthen\b|\b(?:at|in|on|from) (?:\d|a\b|an\b|half|noon|the)"
    r"|\b(?:tomorrow|tonight|today|every|each|daily|weekdays?|on (?:\w+days?|weekends?))\b))",
    re.I,
)
_TO_ME = r"(?: (?:to|for) me)?"
_SINGS = re.compile(
    rf"(?:keep )?sing(?:ing)?(?: me)?{_TO_ME}(?: (?:a|some) (?:songs?|tune))?{_TO_ME}", re.I
)
_NAMES = re.compile(
    r"(?:(?:just |keep )?(?:call|say|shout|us|repeat)(?:ing|e)? )?(?:me )?(?:by )?my name", re.I
)
_CALLS_ME = re.compile(r"(?:just )?call(?:ing)? me (?P<name>\S+(?: \S+)?)", re.I)
_RINGS = re.compile(
    r"(?:just |only )?(?:an? |the )?(?:normal |usual )?"
    r"(?:ring(?:ing|tone)?|alarm|beep(?:ing|s)?|bells?|normal(?:ly)?|as (?:usual|always|now))"
    r"(?: sound)?",
    re.I,
)
_SAYS = re.compile(r"say(?:ing)?:? [\"“']?(?P<say>.+?)[\"”']?", re.I)
_PLAYS = re.compile(r"(?:play|put on|turn on|start)(?:ing)? (?P<music>.+)", re.I)
_MUSICAL = re.compile(
    r"\b(?:music|songs?|playlist|radio|album|jazz|rock|pop|lo-?fi|classical|piano|metal|rap"
    r"|quran)\b|^https?://",
    re.I,
)
_ANY_MUSIC = re.compile(r"(?:(?:some|any|the|a|my|nice|good) )*(?:music|songs?|something)", re.I)
_FROM_NOW = re.compile(
    r"(?:from now on,? |always |please )*wake me(?: up)? (?:by|with) (?P<way>.+?)"
    r"(?: from now on| always| every ?time)*",
    re.I,
)
SPLIT = re.compile(r"\s*;\s*|,?\s+and then\s+|,?\s+then\s+", re.I)


def read_days(text: str) -> tuple[list[int], str]:
    """The days in it, and the text without them."""
    found = _DAYS.search(text)
    if found is None:
        return [], text
    if found["all"]:
        days = EVERY_DAY
    elif found["week"]:
        days = WEEKEND if found["week"].lower().startswith("weekend") else WEEKDAYS
    else:
        said = (found["some"] or found["many"]).lower()
        days = [i for i, name in enumerate(_DAY_NAMES) if name in said]
    return list(days), " ".join(f"{text[: found.start()]} {text[found.end() :]}".split())


def read_when(text: str, now: datetime, morning: bool = True) -> datetime | None:
    """ "at 7", "tomorrow at 6:30", "in 20 minutes", "2026-12-25 07:00". `morning`: a wake-up at 7
    is 7 in the morning, whatever time it's now."""
    from abdoh.local_skills import parse_reminder

    text = " ".join(text.strip(" .,!?").split())
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        pass
    if (
        morning
        and _BARE_CLOCK.search(text)
        and not re.search(
            r"\b(?:[ap]\.?m|evening|afternoon|night|tonight|noon|minutes?|hours?)\b", text, re.I
        )
    ):
        text = re.sub(r"\s*o'?clock\s*$", "", text, flags=re.I) + " am"
    if not re.match(r"(?:in|at|on|after|today|tomorrow|tonight|this|next)\b", text, re.I):
        from abdoh.computer import parse_duration

        text = ("in " if parse_duration(text, only=True) else "at ") + text
    parsed = parse_reminder(f"{text}, to ring", now)
    return parsed[0] if parsed is not None and parsed[1] == "ring" else None


def is_nothing(text: str) -> bool:
    """ "Nothing, I'm good. Don't ask more questions": nothing is to be done."""
    first = next((p for p in map(normalize, _CLAUSES.split(text)) if p), "")
    return bool(_NOTHING.fullmatch(first) or _NOTHING_AND.match(first))


def no_questions(text: str) -> bool:
    """You had enough of being asked."""
    return bool(_NO_QUESTIONS.search(normalize(text.replace("’", "'"))))


def name_in(text: str) -> str | None:
    """The name in an answer to "What should I call you?"; "" for one that says Abdoh knows it
    ("just call my name"); None: there's none in it."""
    parts = [p for p in map(normalize, _CLAUSES.split(text.replace("’", "'"))) if p]
    parts = [p for p in parts if p not in ("sorry", "please", "well", "okay", "ok", "just")]
    if any(_MY_NAME.fullmatch(p) for p in parts):
        return ""
    for part in parts:
        if found := _CALLED.fullmatch(part):
            part = found["name"]
        elif len(parts) > 1:
            continue
        part = re.sub(r" (?:please|then|thanks)$", "", part)
        if len(part.split()) <= 3:
            return part
    return None


def steps_of(text: str) -> list[str]:
    """What to do once you're up, one step each: "play music; tell me the weather"."""
    said = " ".join(str(text or "").split()).strip(" .,")
    if not said or is_nothing(said):
        return []
    return [s.strip(" .,") for s in SPLIT.split(said) if s.strip(" .,")]


def read_way(text: str, answer: bool = False) -> dict | None:
    """How to wake you, in words ("play Queen at full volume", "sing to me", "call me Mo"): the
    fields for it, or None. `answer`: Abdoh asked, so any other words are what to play."""
    said, loud = _FULL.subn(" ", " ".join(text.split()))
    said = re.sub(r"^(?:(?:wake me(?: up)?|please|you can|by|with|just) )+", "", said.strip(" .,!"),
                  flags=re.I)  # fmt: skip
    said = re.sub(r" (?:please|then)$", "", said, flags=re.I).strip()
    out: dict = {"loud": True} if loud else {}
    if not said:
        return out or None
    if _SINGS.fullmatch(said):
        return {"how": SING, **out}
    if _NAMES.fullmatch(said):
        return {"how": NAME, **out}
    if _RINGS.fullmatch(said):
        return {"how": RING, **out}
    if found := _CALLS_ME.fullmatch(said):
        return {"how": NAME, "name": found["name"], **out}
    if found := _SAYS.fullmatch(said):
        return {"say": found["say"], **out}
    found = _PLAYS.fullmatch(said)
    music = found["music"] if found else said
    if not (found or answer or _MUSICAL.search(said)):
        return None
    return {"how": MUSIC, "music": "" if _ANY_MUSIC.fullmatch(music) else music, **out}


def read_way_only(text: str) -> dict | None:
    """ "From now on wake me with music": no time in it."""
    found = _FROM_NOW.fullmatch(" ".join(text.strip().strip(".!?").split()))
    return read_way(found["way"]) if found else None


def read_request(text: str, now: datetime) -> dict | None:
    """A wake-up set in words: its fields for WakeUps.add (`then` only when it was said), or
    None: it isn't one, or not clear enough (the AI reads it)."""
    said = " ".join(text.strip().strip(".!?").split())
    found = _ASKS.match(said)
    if found is None:
        return None
    rest, fields = found["rest"], {}
    until = _UNTIL.search(rest)
    if found["call"] and not (until or found["call"].lower().startswith("keep")):
        return None  # "call me a taxi", "call me Mo"
    for pattern, field, value in ((_UNTIL, "", None), (_NO_SNOOZE, "snooze", False),
                                  (_CHECK, "check", True)):  # fmt: skip
        rest, count = pattern.subn(" ", rest)
        if count and field:
            fields[field] = value
    if where := _WHERE.search(rest):
        rest = f"{rest[: where.start()]} {rest[where.end() :]}"
        fields["where"] = "both" if where["both"] else (
            "phone" if where["where"].lower() == "phone" else "computer")  # fmt: skip
    for found in _WAY.finditer(rest):
        way = read_way(found["way"])
        if way is not None:
            rest = f"{rest[: found.start()]} {rest[found.end() :]}"
            fields.update(way)
            break
    then = _THEN.search(rest)  # "... and play it loud" is about what comes after
    before, after = (rest[: then.start()], rest[then.start() :]) if then else (rest, "")
    before, loud = _FULL.subn(" ", before)
    if loud:
        fields["loud"] = True
    rest = before + after
    days, rest = read_days(" ".join(rest.split()))
    rest = rest.strip(" ,")
    when = read_when(rest, now)
    if when is None:
        then = _THEN.search(rest)
        if then is None or (when := read_when(rest[: then.start()], now)) is None:
            return None
        if read_way(then["then"]) == {"loud": True}:  # "at 7, and loud"
            fields["loud"] = True
        else:
            fields["then"] = steps_of(then["then"])
    if days:
        fields["days"] = days
        when = _clock_from(when, now)
    return {"at": when, **fields}


def _clock_from(when: datetime, now: datetime) -> datetime:
    """For days that repeat only the clock time counts: today's, or tomorrow's when it's over."""
    at = now.replace(hour=when.hour, minute=when.minute, second=0, microsecond=0)
    return at if at > now else at + timedelta(days=1)


def next_clock(clock: datetime, now: datetime) -> datetime:
    """The next time a clock shows this."""
    return _clock_from(clock, now)


def keeps_on(text: str) -> tuple[str, bool]:
    """ "remind me to take my pills at 9, and don't let go": (without those words, True)."""
    left, count = _UNTIL.subn(" ", text)
    return " ".join(left.split()).strip(" ,"), bool(count)


# ----- what the AI writes -----

_KEYS = {"for": "text", "days": "days", "then": "then", "where": "where", "give up": "give_up",
         "pause": "pause", "snooze": "snooze", "check": "check", "at": "at", "when": "at",
         "keep awake": "awake", "wake by": "how", "how": "how", "music": "music", "say": "say",
         "name": "name", "full volume": "loud", "loud": "loud"}  # fmt: skip
_OFF = ("no", "off", "false", "never")


def read_line(line: str, now: datetime) -> dict:
    """ "2026-12-25 07:00 | days: weekdays | then: play music; the weather | snooze: no" as fields.
    Raises WakeUpError."""
    out: dict = {}
    parts = [p.strip() for p in line.split("|")]
    if parts and ":" in parts[0] and parts[0].split(":")[0].strip().lower() in _KEYS:
        parts.insert(0, "")
    first = parts[0]
    for part in parts[1:]:
        key, _, value = part.partition(":")
        name, value = _KEYS.get(key.strip().lower().replace("_", " ")), value.strip()
        if name is None:
            raise WakeUpError(f"I can't set “{key.strip()}” for a wake-up call.")
        if name == "at":
            first = value
        elif name == "days":
            out["days"] = _some_days(value)
        elif name == "then":
            out["then"] = steps_of(value)
        elif name == "how":
            out.update(read_way(value) or {"how": value.lower()})
        elif name == "music":
            out.update(how=MUSIC, music=value)
        elif name in ("snooze", "check", "awake", "loud"):
            out[name] = value.lower() not in _OFF
        elif name == "give_up":
            out[name] = value.split()[0] if value else ""
        elif name == "pause":
            out[name] = _seconds(value)
        else:
            out[name] = value.lower() if name == "where" else value
    if first:
        days, left = read_days(first)
        if days:
            out.setdefault("days", days)
        when = read_when(left, now)
        if when is None:
            raise WakeUpError("I didn't catch when to call you.")
        out["at"] = _clock_from(when, now) if out.get("days") else when
    return out


def _some_days(value: str) -> list[int]:
    low = value.lower().strip()
    if low in ("", "once", "no", "none"):
        return []
    days, _ = read_days(low)
    if days:
        return days
    found = [i for i, name in enumerate(_DAY_NAMES) if re.search(rf"\b{name[:3]}", low)]
    if not found:
        raise WakeUpError("I didn't catch the days.")
    return found


def _seconds(value: str) -> str | float:
    from abdoh.computer import parse_duration

    found = parse_duration(value, only=True)
    if found:
        return found[0]
    try:
        return float(value) * 60  # a bare number: minutes
    except ValueError:
        return value


# ----- saying it -----


def days_text(days: list[int]) -> str:
    if not days:
        return ""
    if days == EVERY_DAY:
        return "every day"
    if days == WEEKDAYS:
        return "every weekday"
    if days == WEEKEND:
        return "every weekend"
    names = [_DAY_NAMES[d].capitalize() for d in days]
    return "every " + (" and ".join([", ".join(names[:-1]), names[-1]]) if names[1:] else names[0])


def when_text(at: datetime, days: list[int], now: datetime) -> str:
    """ "tomorrow at 7 AM", "at 7 AM every weekday"."""
    from abdoh.desk import clock_text

    if days:
        return f"at {clock_text(at, at)} {days_text(days)}"
    said = clock_text(at, now)
    return f"at {said}" if said[0].isdigit() else said
