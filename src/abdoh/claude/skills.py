"""Built-in Claude skills that look at the screen: how to recognize them and what to ask."""

import re

TRANSLATE_PROMPT = (
    "Translate the main text visible in this screenshot into {target}. "
    "If it's long, give the gist in a few sentences."
)
SUMMARIZE_PROMPT = "Summarize the main content of this screenshot in a few spoken sentences."
# After Claude asked to look (ACTION look): the picture, and the request again (the API brain
# doesn't keep the conversation).
LOOK_FOLLOW_UP = (
    "Here is the screenshot you asked for: the screen the user is using.{window} Their request "
    'was: "{request}". Answer it now from what you see, in a few spoken sentences. Quote short '
    "pieces of text exactly when they matter. If they asked you to read something, read it as "
    "written, up to twelve sentences. If they asked you to do something with it (put it in the "
    "calendar, remember it, set a reminder), do that now with its ACTION line. Don't ask to look "
    "again."
)
LOOK_WINDOW = ' The window in front is "{title}"{program}.'
SCREEN_ATTACHED = (
    "(Here is the screen the user is using right now.{window} Answer directly from what you "
    "see — don't emit ACTION look.) "
)


def look_follow_up(request: str, title: str = "", program: str = "") -> str:
    window = ""
    if title:
        window = LOOK_WINDOW.format(title=title, program=f" ({program})" if program else "")
    return LOOK_FOLLOW_UP.format(window=window, request=request)


def screen_attached_note(title: str = "", program: str = "") -> str:
    window = ""
    if title:
        window = LOOK_WINDOW.format(title=title, program=f" ({program})" if program else "")
    return SCREEN_ATTACHED.format(window=window)


_TARGET = re.compile(r"\b(?:to|into)\s+([a-z]+)\s*$")
_WATCH_INTENT = re.compile(
    r"\b(?:watch(?:ing)? (?:my |the )?screen|keep watching|keep an eye on|"
    r"look at (?:my |the )?screen while\b|monitor (?:my |the )?screen)\b",
    re.I,
)
_EXPLICIT_SCREEN = re.compile(
    r"\b(?:"
    r"look at (?:my |the |this )?(?:screen|monitor|page|window|tab)\b"
    r"|(?:on|of) (?:my |the |this )?(?:screen|monitor)\b"
    r"|(?:on|in) this (?:page|window|tab|screen)\b"
    r"|what am i looking at\b"
    r"|can you see (?:my |the )?(?:screen|monitor|page|window)\b"
    r"|read (?:my |the |this )?(?:screen|page)\b"
    r")",
    re.I,
)
_DRAW_SCREEN = re.compile(
    r"\b(?:"
    r"point (?:at|to|me|right at|out where)\b"
    r"|show me where (?:to click|it is|the\b)"
    r"|(?:circle|highlight) (?:the |where |it\b|this\b)"
    r"|draw (?:on (?:my |the )?screen\b|an? (?:arrow|box|circle)\b|where\b|again\b|me where\b)"
    r")",
    re.I,
)
_RECENT_LOOK_FOLLOWUP = re.compile(
    r"\b(?:"
    r"check (?:it |the (?:screen|page) )?(?:now|again)\b"
    r"|look (?:now|again)\b"
    r"|see (?:it )?(?:now|again)\b"
    r"|(?:how|what) about now\b"
    r"|do you see it now\b"
    r"|where is it now\b"
    r"|i(?:'?m| am) (?:already )?(?:down|at the bottom|at the top|there|scrolled)\b"
    r"|i (?:just )?scrolled\b"
    r"|draw (?:it|now|again)\b"
    r"|point (?:at it|again|now)\b"
    r")",
    re.I,
)


def wants_screen(text: str, *, recent_screen: bool = False, can_draw: bool = True) -> bool:
    """True when a desktop request clearly wants Abdoh to see the screen immediately on Turn 1
    (eliminating an extra LLM round-trip for ACTION look). Conservative so normal questions and
    Watch-Mode setup requests still stay text-only."""
    if not text or _WATCH_INTENT.search(text):
        return False
    if _EXPLICIT_SCREEN.search(text):
        return True
    if can_draw and _DRAW_SCREEN.search(text):
        return True
    if recent_screen and _RECENT_LOOK_FOLLOWUP.search(text):
        return True
    return False


def parse_target_language(request: str) -> str | None:
    """'translate my screen to arabic' -> 'Arabic'."""
    m = _TARGET.search(request.lower().strip())
    return m.group(1).capitalize() if m and m.group(1) != "screen" else None


def is_translate_request(words: set[str]) -> bool:
    return "translate" in words and "screen" in words


def is_summarize_request(words: set[str]) -> bool:
    return bool(words & {"summarize", "summarise", "summary"}) and "screen" in words
