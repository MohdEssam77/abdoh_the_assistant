"""Pictures for the board: `[picture: margherita pizza]` (a search) or `[picture: https://...]`
(a link Claude found).

A search asks Wikimedia Commons first (free licenses, fast: 0.9 s on 2026-11-25) and Openverse
when Commons has nothing (slower, 15 s that day, and 20 searches a minute). The picture is
downloaded by Abdoh (https only, an image, at most MAX_BYTES), kept in <app_dir>/board/ for a
week, and given to the page as a data: URL, so the page never loads anything from the internet.
Each picture has a credit line: who made it and its license.
"""

import base64
import hashlib
import html
import ipaddress
import json
import logging
import re
import shutil
import socket
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

from abdoh import __version__
from abdoh_core.files import write_atomic

log = logging.getLogger(__name__)

FOLDER = "board"
MAX_BYTES = 5_000_000
MAX_REDIRECTS = 5
KEEP_DAYS = 7
_resolve = socket.getaddrinfo


def _is_public_ip(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _check_public_https(url: str, resolve=None) -> None:
    """Allow only public HTTPS destinations (prevents SSRF and HTTPS->HTTP downgrade)."""
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        raise PictureError("I only open pictures from secure (https) links.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise PictureError("I only open pictures from public web addresses.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not _is_public_ip(host):
            raise PictureError("I only open pictures from public web addresses.")
        return
    lookup = _resolve if resolve is None else resolve
    try:
        infos = lookup(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as e:
        raise PictureError("That picture didn't load.") from e
    if not infos or not all(_is_public_ip(info[4][0]) for info in infos):
        raise PictureError("I only open pictures from public web addresses.")


TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}
COMMONS = "https://commons.wikimedia.org/w/api.php"
OPENVERSE = "https://api.openverse.org/v1/images/"
# Wikimedia asks automated clients to say who they are: the app, never the user.
HEADERS = {
    "User-Agent": f"Abdoh/{__version__} (https://github.com/MohdEssam77/abdoh_the_assistant)"
}
WIDTH = 1024  # Commons scales the picture down for us
# A picture line on the board: [picture: what]
LINE = re.compile(r"^[ \t]*\[picture:[ \t]*(.+?)[ \t]*\][ \t]*$", re.IGNORECASE | re.MULTILINE)
LICENSES = {
    "by": "CC BY", "by-sa": "CC BY-SA", "by-nd": "CC BY-ND", "by-nc": "CC BY-NC",
    "by-nc-sa": "CC BY-NC-SA", "by-nc-nd": "CC BY-NC-ND", "cc0": "CC0", "pdm": "Public domain",
}  # fmt: skip


class PictureError(RuntimeError):
    """No picture: the message is safe to show and say."""


@dataclass
class Picture:
    path: Path
    mime: str
    credit: str  # "Photo: Shisma, CC BY 4.0, Wikimedia Commons"
    title: str = ""
    ai: bool = False  # made by AI ([picture: draw: ...])
    saved: str = ""  # ... and its copy in Pictures\Abdoh ("" if it couldn't be kept)

    def data_url(self) -> str:
        data = base64.b64encode(self.path.read_bytes()).decode("ascii")
        return f"data:{self.mime};base64,{data}"


# Every picture made by AI is kept (it cost money): <Pictures>\Abdoh\<date> <a few words>.png
AI_FOLDER = "Abdoh"
NAME_WORDS = 6


def keep_copy(data: bytes, mime: str, description: str, folder: Path, now=None) -> Path:
    """Write an AI picture into `folder` as "2026-12-07 a really cool coffee mug.png" (with
    " (2)" when that name is taken). Raises OSError."""
    words = re.sub(r"[^\w\s-]", " ", description).split()[:NAME_WORDS]
    stem = f"{(now or datetime.now()):%Y-%m-%d} {' '.join(words)}".strip()[:80].strip()
    ext = TYPES.get(mime, ".png")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / f"{stem}{ext}", 2
    while path.exists():
        path, n = folder / f"{stem} ({n}){ext}", n + 1
    path.write_bytes(data)
    return path


def copy_to(source: Path, folder: Path) -> Path:
    """Copy a kept picture into another folder, keeping its name (" (2)" when taken)."""
    source, folder = Path(source), Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / source.name, 2
    while path.exists():
        path, n = folder / f"{source.stem} ({n}){source.suffix}", n + 1
    shutil.copy2(source, path)
    return path


def latest(folder: Path) -> Path | None:
    """The newest picture in `folder` (the AI pictures folder), or None."""
    try:
        found = [p for p in Path(folder).iterdir() if p.suffix.lower() in TYPES.values()]
    except OSError:
        return None
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def picture_lines(text: str) -> list[str]:
    """What the board asks pictures of, in order: ["margherita pizza", "https://..."]."""
    return [m.group(1) for m in LINE.finditer(text or "")]


# Words a picture search does better without ("authentic Roman spaghetti carbonara with
# guanciale" found nothing on Commons; "spaghetti carbonara" does).
_FILLER = {
    "a", "an", "the", "with", "and", "of", "in", "on", "for", "at", "to", "from", "by", "some",
    "very", "real", "authentic", "traditional", "classic", "typical", "fresh", "delicious",
    "beautiful", "nice", "good", "proper", "photo", "picture", "image", "closeup", "close-up",
}  # fmt: skip
MAX_SEARCHES = 6


def searches(what: str) -> list[str]:
    """What to search for, best first: the words as given, without filler words, then shorter
    runs of them (three words, then two, from the end: the thing is usually last)."""
    words = what.split()
    content = [w for w in words if w.lower().strip(",.") not in _FILLER]
    tries = [" ".join(words), " ".join(content)]
    for size in (3, 2):
        tries += [" ".join(content[i : i + size]) for i in range(len(content) - size, -1, -1)]
    unique = [t for i, t in enumerate(tries) if t and t not in tries[:i]]
    return unique[:MAX_SEARCHES]


def _plain(markup: str) -> str:
    """Commons' artist field is HTML: just its words."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup or "")).split())


class Pictures:
    """Finds and keeps pictures. `http` is an httpx.Client (a fake one in tests)."""

    def __init__(self, folder: Path, http=None, ai=None, resolve=None):
        self.folder = Path(folder)
        self._http = http
        # ai(description) -> (bytes, mime, credit): a picture made by AI (OpenRouter); raises
        # PictureError when it can't (no key, too little credit)
        self._ai = ai
        self._resolve = resolve

    def _client(self):
        if self._http is None:
            import httpx

            self._http = httpx.Client(timeout=20.0, follow_redirects=False, headers=HEADERS)
        return self._http

    def find(self, what: str) -> Picture:
        """A picture for `what`: a link, or a search. Raises PictureError."""
        what = " ".join(str(what or "").split())
        if not what:
            raise PictureError("There's nothing to look for.")
        if what.lower().startswith("draw:"):
            return self._draw(what[5:].strip())
        found = self._find(what)
        note = {"file": found.path.name, "credit": found.credit, "title": found.title}
        try:
            write_atomic(self._note(what), json.dumps(note, ensure_ascii=False))
        except OSError:
            log.debug("Couldn't note which picture it was", exc_info=True)
        return found

    def _note(self, what: str) -> Path:
        return self.folder / f"found-{hashlib.sha1(what.encode('utf-8')).hexdigest()[:20]}.json"

    def kept(self, what: str) -> Picture | None:
        """The picture shown for `what` before, if it's still here: nothing is searched for,
        downloaded or paid."""
        what = " ".join(str(what or "").split())
        if what.lower().startswith("draw:"):
            return self._drawn(what[5:].strip())
        try:
            note = json.loads(self._note(what).read_text(encoding="utf-8"))
            path = self.folder / Path(note["file"]).name
            mime = next(m for m, ext in TYPES.items() if ext == path.suffix)
            return Picture(path, mime, note["credit"], note["title"]) if path.is_file() else None
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            return None

    def _find(self, what: str) -> Picture:
        if what.lower().startswith("http://"):
            raise PictureError("I only open pictures from secure (https) links.")
        if what.lower().startswith("https://"):
            host = urlparse(what).hostname or "the web"
            return self._keep(what, f"From {host}", what)
        tries = searches(what)
        # Commons with each wording (fast), then Openverse once (slow, few searches a minute)
        for search, words in [(self._commons, t) for t in tries] + [(self._openverse, tries[-1])]:
            try:
                found = search(words)
            except PictureError:
                raise
            except Exception as e:  # one source down: try the next
                log.info("Picture search failed (%s): %s", search.__name__, e)
                continue
            for url, credit, title in found:
                try:
                    return self._keep(url, credit, title)
                except PictureError as e:
                    log.info("Skipped a picture of %r: %s", what, e)
        raise PictureError(f"I couldn't find a picture of {what}.")

    def _draw(self, description: str) -> Picture:
        """A picture made by AI, once per description (asked again, it's the same one: no
        second charge)."""
        if not description:
            raise PictureError("There's nothing to draw.")
        if (drawn := self._drawn(description)) is not None:
            return drawn
        name = self._drawing(description)
        credit_file = self.folder / f"{name}.txt"
        saved_file = self.folder / f"{name}.saved"  # where its copy went
        if self._ai is None:
            raise PictureError("I can't make pictures with AI here.")
        made = self._ai(description)  # (bytes, mime, credit) and, maybe, where its copy went
        data, mime, credit = made[:3]
        saved = str(made[3]) if len(made) > 3 and made[3] else ""
        mime = mime if mime in TYPES else "image/png"
        self.folder.mkdir(parents=True, exist_ok=True)
        kept = self.folder / f"{name}{TYPES[mime]}"
        kept.write_bytes(data)
        credit_file.write_text(credit, encoding="utf-8")
        if saved:
            saved_file.write_text(saved, encoding="utf-8")
        return Picture(kept, mime, credit, description, ai=True, saved=saved)

    @staticmethod
    def _drawing(description: str) -> str:
        return "ai-" + hashlib.sha1(description.encode("utf-8")).hexdigest()[:20]

    def _drawn(self, description: str) -> Picture | None:
        name = self._drawing(description)
        credit_file, saved_file = self.folder / f"{name}.txt", self.folder / f"{name}.saved"
        for mime, ext in TYPES.items():
            kept = self.folder / f"{name}{ext}"
            if kept.exists():
                credit = credit_file.read_text(encoding="utf-8") if credit_file.exists() else ""
                saved = saved_file.read_text(encoding="utf-8") if saved_file.exists() else ""
                return Picture(kept, mime, credit or "Made by AI", description, True, saved)
        return None

    def _commons(self, what: str) -> list[tuple[str, str, str]]:
        r = self._client().get(COMMONS, params={
            "action": "query", "format": "json", "generator": "search",
            "gsrsearch": f"{what} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 5,
            "prop": "imageinfo", "iiprop": "url|extmetadata|mime", "iiurlwidth": WIDTH,
        })  # fmt: skip
        r.raise_for_status()
        pages = sorted(((r.json().get("query") or {}).get("pages") or {}).values(),
                       key=lambda p: p.get("index", 0))  # fmt: skip
        found = []
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            url = info.get("thumburl") or info.get("url")
            if not url or info.get("mime") not in TYPES:
                continue
            artist = _plain((meta.get("Artist") or {}).get("value", "")) or "unknown"
            license_ = (meta.get("LicenseShortName") or {}).get("value") or "see Wikimedia Commons"
            title = re.sub(r"^File:|\.\w+$", "", page.get("title", ""))
            found.append((url, f"Photo: {artist}, {license_}, Wikimedia Commons", title))
        return found

    def _openverse(self, what: str) -> list[tuple[str, str, str]]:
        r = self._client().get(OPENVERSE, params={"q": what, "page_size": 5, "mature": "false"})
        if r.status_code == 429:
            raise PictureError("The picture search is busy. Try again in a minute.")
        r.raise_for_status()
        found = []
        for item in r.json().get("results") or []:
            if not item.get("url"):
                continue
            license_ = LICENSES.get(item.get("license", ""), str(item.get("license", "")).upper())
            version = item.get("license_version") or ""
            credit = f"Photo: {item.get('creator') or 'unknown'}, {license_} {version}".strip()
            found.append((item["url"], f"{credit}, {item.get('source') or 'Openverse'}",
                          item.get("title") or ""))  # fmt: skip
        return found

    def _keep(self, url: str, credit: str, title: str) -> Picture:
        """Download a picture (once: kept by its address), checking it really is one."""
        name = hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]
        for mime, ext in TYPES.items():
            kept = self.folder / f"{name}{ext}"
            if kept.exists():
                return Picture(kept, mime, credit, title)
        if not url.lower().startswith("https://"):
            raise PictureError("I only open pictures from secure (https) links.")
        current = url
        try:
            for _ in range(MAX_REDIRECTS + 1):
                _check_public_https(current, self._resolve)
                with self._client().stream("GET", current, follow_redirects=False) as r:
                    if r.status_code in (301, 302, 303, 307, 308):
                        location = r.headers.get("location")
                        if not location:
                            raise PictureError(f"That picture didn't load ({r.status_code}).")
                        current = urljoin(current, location)
                        continue
                    if r.status_code != 200:
                        raise PictureError(f"That picture didn't load ({r.status_code}).")
                    mime = r.headers.get("content-type", "").split(";")[0].strip().lower()
                    if mime not in TYPES:
                        raise PictureError("That link isn't a picture.")
                    size = int(r.headers.get("content-length") or 0)
                    if size > MAX_BYTES:
                        raise PictureError("That picture is too big.")
                    data = b""
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) > MAX_BYTES:
                            raise PictureError("That picture is too big.")
                    break
            else:
                raise PictureError("That picture redirected too many times.")
        except PictureError:
            raise
        except Exception as e:
            log.info("Couldn't download %s: %s", url, e)
            raise PictureError("That picture didn't load.") from e
        self.folder.mkdir(parents=True, exist_ok=True)
        kept = self.folder / f"{name}{TYPES[mime]}"
        kept.write_bytes(data)
        return Picture(kept, mime, credit, title)

    def clean(self, days: int = KEEP_DAYS, now: float | None = None) -> int:
        """Delete pictures older than `days`. Returns how many."""
        cutoff = (now or time.time()) - days * 86400
        gone = 0
        for path in self.folder.glob("*") if self.folder.exists() else []:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
                gone += 1
        return gone
