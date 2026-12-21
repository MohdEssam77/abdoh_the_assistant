"""Google Contacts for Abdoh, through the People API: "email Sam", "invite Lea".

The AI writes the name it heard where an address goes, and Abdoh looks the address up here
(act.py). The contacts never go to the AI as a list: only a name that fits several people, or
none, is said back, so the user can say which one. Only the contacts the user saved are
looked at; they're kept in memory for a few minutes, never on disk.
"""

import difflib
import logging
import re
import threading
import time
import unicodedata

from abdoh.google.auth import CONTACTS_SCOPE, Account, GoogleError, Session

log = logging.getLogger(__name__)

URL = "https://people.googleapis.com/v1/people/me/connections"
FIELDS = "names,nicknames,emailAddresses"
PAGE, PAGES = 1000, 20
CACHE_SECONDS = 600.0
NEAR = 0.75  # how alike a misheard name has to be, to be offered (never used by itself)
SHOWN = 4  # names said in one question
FAILED = "Google Contacts couldn't be asked: {why}"
SEVERAL = "I found several people called {who}: {names}. Which one?"
NEARLY = "I couldn't find {who} in your contacts. Did you mean {names}?"
NOBODY = "I couldn't find an email address for {who} in your contacts. What is it?"


class WhoError(ValueError):
    """The name isn't one person with an address; the message asks the user."""


def _words(text: str) -> list[str]:
    """ "José  Müller" -> ["jose", "muller"]."""
    plain = unicodedata.normalize("NFKD", str(text or "").casefold())
    return re.findall(r"\w+", "".join(c for c in plain if not unicodedata.combining(c)))


def _person(found: dict) -> dict | None:
    """{"name", "names", "email"}; None without a name or an address."""

    def main(kind: str) -> list[dict]:
        items = [i for i in found.get(kind) or [] if isinstance(i, dict)]
        return sorted(items, key=lambda i: not (i.get("metadata") or {}).get("primary"))

    emails = [str(e.get("value") or "").strip() for e in main("emailAddresses")]
    emails = [e for e in emails if re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", e)]
    names = [str(n.get("displayName") or "") for n in main("names")]
    names += [str(n.get("value") or "") for n in main("nicknames")]
    # a name goes into a To line: without what has a meaning there
    names = [" ".join(re.sub(r'[",;:<>()\[\]\\|@]', " ", n).split()) for n in names]
    names = [n for n in names if n]
    return {"name": names[0], "names": names, "email": emails[0]} if names and emails else None


def _or(people: list[dict]) -> str:
    """ "Sam Lee or Sam Fox", with the address where two have the same name."""
    names = [p["name"] for p in people]
    said = [f"{p['name']} ({p['email']})" if names.count(p["name"]) > 1 else p["name"]
            for p in people[:SHOWN]]  # fmt: skip
    return said[0] if len(said) == 1 else f"{', '.join(said[:-1])} or {said[-1]}"


class Contacts:
    def __init__(self, session: Session, clock=time.monotonic):
        self.session = session
        self._clock = clock
        self._lock = threading.Lock()
        self._kept: tuple[float, list[dict]] | None = None

    def people(self) -> list[dict]:
        with self._lock:
            if self._kept is None or self._clock() - self._kept[0] > CACHE_SECONDS:
                self._kept = (self._clock(), self._ask())
            return self._kept[1]

    def _ask(self) -> list[dict]:
        people, page = {}, ""
        for _ in range(PAGES):
            params = {"personFields": FIELDS, "pageSize": PAGE}
            if page:
                params["pageToken"] = page
            r = self.session.call("GET", URL, params=params)
            try:
                answer = r.json()
            except ValueError:
                answer = {}
            if r.status_code >= 400:
                error = answer.get("error")
                why = error.get("message", "") if isinstance(error, dict) else ""
                log.info("Google Contacts said %s: %s", r.status_code, why[:200])
                raise GoogleError(FAILED.format(why=why or f"error {r.status_code}"))
            for person in map(_person, answer.get("connections") or []):
                if person:
                    people.setdefault((person["email"].lower(), person["name"]), person)
            page = answer.get("nextPageToken") or ""
            if not page:
                break
        return list(people.values())

    def who(self, name: str) -> dict:
        """The one person called `name`; WhoError (a question) for several or none."""
        asked = _words(name)
        if not asked:
            raise WhoError(NOBODY.format(who=name))
        known = [(p, [_words(n) for n in p["names"]]) for p in self.people()]
        found = [p for p, names in known if asked in names]
        found = found or [p for p, names in known if any(set(asked) <= set(n) for n in names)]
        if len({p["email"].lower() for p in found}) == 1:
            return found[0]
        if found:
            raise WhoError(SEVERAL.format(who=name, names=_or(found)))

        def like(names: list[list[str]]) -> float:
            """How alike the closest name is: each word asked for, against its best word."""
            return max((min(max(1.0 if w.startswith(a) and len(a) > 2 else
                                difflib.SequenceMatcher(None, a, w).ratio() for w in n)
                            for a in asked) for n in names if n), default=0.0)  # fmt: skip

        near = sorted(((like(names), p) for p, names in known), key=lambda x: -x[0])
        near = [p for score, p in near if score >= NEAR]
        if near:
            raise WhoError(NEARLY.format(who=name, names=_or(near)))
        raise WhoError(NOBODY.format(who=name))


def with_addresses(text: str, contacts: Contacts | None) -> tuple[str, bool]:
    """ "Sam, lea@x.org" -> ("Sam Lee <sam@y.org>, lea@x.org", True): a name without an address
    gets the contact's. True when one was looked up. Unchanged without contacts."""
    text = str(text or "").strip()
    if contacts is None or not text:
        return text, False
    found, looked = [], False
    for item in re.split(r"""[,;](?=(?:[^"]*"[^"]*")*[^"]*$)|\s+and\s+""", text):
        item = item.strip()
        if item and "@" not in item:
            person = contacts.who(item)
            item, looked = f"{person['name']} <{person['email']}>", True
        if item:
            found.append(item)
    return (", ".join(found), True) if looked else (text, False)


def contacts_lookup(contacts: Contacts, arg: str) -> tuple[str, str]:
    """ACTION contacts: find | Sam, Anna Berg -> what was found for each name: its address, or
    the people it could be (with theirs, so the AI can ask which one). Any AI uses it, also one
    sending with its own mail connector."""
    parts = [p.strip() for p in str(arg or "").split("|")]
    verb = len(parts) > 1 and parts[0].lower() in ("find", "who", "search")
    names = parts[1] if verb else parts[0]
    asked = [n.strip() for n in re.split(r"[,;]|\s+and\s+", names) if n.strip()][:8]
    if not asked:
        return "Google Contacts", "(No name was given.)"
    lines = []
    for name in asked:
        try:
            person = contacts.who(name)
            lines.append(f"{name}: {person['name']} <{person['email']}>")
        except WhoError as e:
            near = _candidates(contacts, name)
            lines.append(f"{name}: {e}" + (f" Possible: {near}" if near else ""))
    return "Google Contacts", "\n".join(lines)


def _candidates(contacts: Contacts, name: str) -> str:
    """Up to SHOWN people whose name has a word like one asked for, with their addresses."""
    asked = _words(name)
    found = []
    for p in contacts.people():
        words = [w for n in p["names"] for w in _words(n)]
        if any(w.startswith(a[:3]) for a in asked if len(a) > 2 for w in words):
            found.append(f"{p['name']} <{p['email']}>")
        if len(found) >= SHOWN:
            break
    return "; ".join(found)


def connected_contacts(cfg) -> Contacts | None:
    """Google Contacts, if Google is connected with the contacts allowed."""
    account = Account.of(cfg)
    return Contacts(Session(account)) if account.can(CONTACTS_SCOPE) else None
