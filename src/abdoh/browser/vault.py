"""Site registry, isolated profile directories, and encrypted session backup for Abdoh's
private browser (Story 226).

Sites are stored in ``<app_dir>/browser/sites.yaml`` and persistent Chromium profiles live in
``<app_dir>/browser/profiles/<profile>/``. Optional portable ``storage_state`` snapshots are
encrypted at rest via Windows DPAPI on ``win32`` or AES-GCM (``cryptography``) on Linux/macOS.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yaml

from abdoh.browser.policy import normalize_origin
from abdoh_core.files import read_bytes, read_saved, write_atomic, write_bytes

log = logging.getLogger(__name__)

TRUST_TIERS = ("read_only", "ask_first", "full_access", "blocked")
LOGIN_STATES = ("ok", "needs_login", "unknown")
_SAFE_SLUG = re.compile(r"[^a-z0-9_-]+")
_URLISH = re.compile(r"https?://\S+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)+\.[a-z]{2,}\b", re.I)
# Words that say nothing about which site is meant.
_COMMON_WORDS = {
    "www", "https", "http", "com", "de", "org", "net", "edu", "the", "my", "a", "an", "on", "in",
    "of", "for", "and", "to", "check", "read", "open", "site", "page", "what", "is", "are",
    "new", "any", "all", "me", "your", "browser",
}  # fmt: skip


KEEP_ALIVE_MINUTES = (5, 10)  # how often a site that signs people out is read: at most, at first
_SUBDOMAIN_WORDS = {"www", "m", "web", "app", "apps", "my", "portal", "online", "home", "en", "de"}
MAX_NAME = 40


def nice_name(url: str) -> str:
    """A site's name from its address: cms.sic.saarland -> CMS, moodle.uni-saarland.de ->
    Moodle, www.github.com -> Github (the user can rename it)."""
    host = (urlparse(url if "://" in str(url) else f"https://{url}").hostname or "").lower()
    if not host:
        return "Site"
    if re.fullmatch(r"[\d.]+|[\da-f:]+", host):
        return host  # an address by number
    labels = [part for part in host.split(".") if part]
    while len(labels) > 2 and labels[0] in _SUBDOMAIN_WORDS:
        labels = labels[1:]
    word = labels[0].replace("-", " ").replace("_", " ").strip() or host
    return word.upper() if len(word) <= 3 else word.title()


def _slug(text: str, fallback: str = "site") -> str:
    cleaned = _SAFE_SLUG.sub("-", str(text or "").lower()).strip("-_")
    return (cleaned[:48] or fallback).strip("-_") or fallback


def _encrypt_bytes(data: bytes, key_path: Path) -> bytes:
    """Encrypt `data` at rest: DPAPI on Windows, AES-256-GCM via cryptography elsewhere."""
    if sys.platform == "win32":
        from abdoh.claude.chatgpt import _protect

        return b"DPAPI1:" + _protect(data)
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = _load_or_create_key(key_path)
    nonce = secrets.token_bytes(12)
    return b"AESG1:" + nonce + AESGCM(key).encrypt(nonce, data, None)


def _decrypt_bytes(blob: bytes, key_path: Path) -> bytes:
    if blob.startswith(b"DPAPI1:") and sys.platform == "win32":
        from abdoh.claude.chatgpt import _unprotect

        return _unprotect(blob[7:])
    if blob.startswith(b"AESG1:"):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        raw = blob[6:]
        if len(raw) < 28:
            raise ValueError("Corrupted encrypted browser state.")
        key = _load_or_create_key(key_path)
        return AESGCM(key).decrypt(raw[:12], raw[12:], None)
    raise ValueError("Unknown encrypted browser state format.")


def _load_or_create_key(key_path: Path) -> bytes:
    env_hex = os.environ.get("ABDOH_VAULT_KEY", "").strip()
    if env_hex:
        raw = bytes.fromhex(env_hex)
        if len(raw) == 32:
            return raw
    if key_path.is_file():
        raw = key_path.read_bytes()
        if len(raw) == 32:
            return raw
    key_path.parent.mkdir(parents=True, exist_ok=True)
    raw = secrets.token_bytes(32)
    key_path.write_bytes(raw)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return raw


@dataclass
class Site:
    id: str
    name: str
    url: str
    profile: str = "general"
    allowed_origins: list[str] = field(default_factory=list)
    trust: str = "read_only"
    login_status: str = "unknown"
    headless_fallback: bool = False
    recipe: dict | None = None
    last_seen: float = 0.0
    watch: str = ""  # "on": Abdoh made its routine; "off": the user stopped it (not made again)
    last_ok: float = 0.0  # when it last read signed in
    keep_alive: int = 0  # minutes: it signs people out when unused, so it's read this often
    account: bool = False  # the user has one: signed in to it in Abdoh's window, or its pages
    # showed a way to sign out (so one showing only a way in is signed out)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> Site:
        url = str(raw.get("url") or "").strip()
        origin = normalize_origin(url)
        origins = [
            normalize_origin(o) for o in (raw.get("allowed_origins") or []) if normalize_origin(o)
        ]
        if origin and origin not in origins:
            origins.insert(0, origin)
        trust = str(raw.get("trust") or "read_only")
        if trust not in TRUST_TIERS:
            trust = "read_only"
        login_status = str(raw.get("login_status") or "unknown")
        if login_status not in LOGIN_STATES:
            login_status = "unknown"
        return cls(
            id=_slug(raw.get("id") or urlparse(url).hostname or "site"),
            name=str(raw.get("name") or urlparse(url).hostname or "Site").strip(),
            url=url,
            profile=_slug(raw.get("profile") or "general", fallback="general"),
            allowed_origins=origins,
            trust=trust,
            login_status=login_status,
            headless_fallback=bool(raw.get("headless_fallback", False)),
            recipe=raw.get("recipe") if isinstance(raw.get("recipe"), dict) else None,
            last_seen=float(raw.get("last_seen") or 0.0),
            watch=str(raw.get("watch") or "") if raw.get("watch") in ("on", "off") else "",
            last_ok=float(raw.get("last_ok") or 0.0),
            keep_alive=max(0, int(raw.get("keep_alive") or 0)),
            account=bool(raw.get("account") or raw.get("sign_out_seen")),
        )


class SiteVault:
    """Manages `<app_dir>/browser/sites.yaml`, isolated profile dirs, and encrypted state."""

    def __init__(self, app_dir: Path):
        self.root = Path(app_dir) / "browser"
        self.sites_path = self.root / "sites.yaml"
        self.profiles_root = self.root / "profiles"
        self.states_root = self.root / "states"
        self._key_path = self.root / ".vault.key"
        self._lock = threading.RLock()
        self._sites: dict[str, Site] = {}
        self._load()

    def _load(self) -> None:
        raw = read_saved(self.sites_path, parse=yaml.safe_load)
        entries = raw.get("sites") if isinstance(raw, dict) else raw
        if not isinstance(entries, list):
            return
        for item in entries:
            if isinstance(item, dict) and item.get("url"):
                site = Site.from_dict(item)
                self._sites[site.id] = site

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = {"sites": [s.to_dict() for s in self._sites.values()]}
        write_atomic(self.sites_path, yaml.safe_dump(payload, sort_keys=False, allow_unicode=True))

    def profile_dir(self, profile: str = "general") -> Path:
        """Isolated Chromium user-data-dir strictly inside `<app_dir>/browser/profiles/`."""
        safe = _slug(profile or "general", fallback="general")
        target = (self.profiles_root / safe).resolve()
        base = self.profiles_root.resolve()
        if target != base and not target.is_relative_to(base):
            raise ValueError("Invalid browser profile name.")
        target.mkdir(parents=True, exist_ok=True)
        return target

    def list_sites(self) -> list[Site]:
        with self._lock:
            return [Site.from_dict(s.to_dict()) for s in self._sites.values()]

    def get(self, key: str) -> Site | None:
        """Find a site by id, name, or matching origin/URL."""
        needle = str(key or "").strip()
        if not needle:
            return None
        origin = normalize_origin(needle)
        low = needle.lower()
        with self._lock:
            if needle in self._sites:
                return Site.from_dict(self._sites[needle].to_dict())
            for site in self._sites.values():
                if site.name.lower() == low or (origin and origin in site.allowed_origins):
                    return Site.from_dict(site.to_dict())
        return None

    def find(self, text: str) -> Site | None:
        """The site a request is about: its id, name or URL, a URL or host in the text, or the
        site sharing the most words with it ("check my CMS courses" -> cms.sic.saarland)."""
        text = str(text or "").strip()
        site = self.get(text)
        if site is not None:
            return site
        for found in _URLISH.findall(text):
            site = self.get(found)
            if site is not None:
                return site
        words = set(re.findall(r"[a-z0-9]+", text.lower())) - _COMMON_WORDS
        if not words:
            return None
        best, score = None, 0
        with self._lock:
            for s in self._sites.values():
                host = urlparse(s.url).hostname or ""
                hay = set(re.findall(r"[a-z0-9]+", f"{s.name} {s.id} {host}".lower()))
                hits = len(words & (hay - _COMMON_WORDS))
                if hits > score:
                    best, score = s, hits
        return Site.from_dict(best.to_dict()) if best is not None else None

    def for_task(self, text: str) -> Site | None:
        """The site a task is about. One it gives the full address of, which isn't one of the
        user's, is that site just for this task (nothing is kept)."""
        for found in re.findall(r"https?://[^\s|<>\"“”]+", str(text or ""), re.I):
            url = found.rstrip(".,;:!?)'")
            if not normalize_origin(url):
                continue
            return self.get(url) or Site(
                id=_slug(urlparse(url).hostname or "site"),
                name=nice_name(url),
                url=url,
                allowed_origins=[normalize_origin(url)],
                trust="ask_first",
            )
        return self.find(text)

    def register(
        self,
        url: str,
        name: str = "",
        profile: str = "general",
        trust: str = "ask_first",
        login_status: str = "unknown",
        extra_origins: list[str] | None = None,
    ) -> Site:
        origin = normalize_origin(url)
        if not origin:
            raise ValueError(f"Not a valid http/https URL: {url!r}")
        full_url = url.strip() if "://" in url else f"https://{url.strip()}"
        host = urlparse(full_url).hostname or "site"
        with self._lock:
            existing = self.get(origin)
            if existing is not None:
                site = self._sites[existing.id]
                if name:
                    site.name = name.strip()
                if login_status in LOGIN_STATES and login_status != "unknown":
                    site.login_status = login_status
                for extra in extra_origins or []:
                    norm = normalize_origin(extra)
                    if norm and norm not in site.allowed_origins:
                        site.allowed_origins.append(norm)
                site.last_seen = time.time()
                self._save()
                return Site.from_dict(site.to_dict())
            site_id = _slug(name or host)
            if not name:  # a readable name; the host when another site has it already
                name = nice_name(full_url)
                if any(s.name.lower() == name.lower() for s in self._sites.values()):
                    name = host
            base_id = site_id
            n = 2
            while site_id in self._sites:
                site_id = f"{base_id}-{n}"
                n += 1
            origins = [origin]
            for extra in extra_origins or []:
                norm = normalize_origin(extra)
                if norm and norm not in origins:
                    origins.append(norm)
            site = Site(
                id=site_id,
                name=(name or host).strip(),
                url=full_url,
                profile=_slug(profile or "general", fallback="general"),
                allowed_origins=origins,
                trust=trust if trust in TRUST_TIERS else "read_only",
                login_status=login_status if login_status in LOGIN_STATES else "unknown",
                last_seen=time.time(),
            )
            self._sites[site.id] = site
            self._save()
            return Site.from_dict(site.to_dict())

    def set_trust(self, site_id: str, trust: str) -> Site | None:
        if trust not in TRUST_TIERS:
            raise ValueError(f"Unknown trust tier: {trust!r}")
        with self._lock:
            site = self._sites.get(site_id)
            if site is None:
                return None
            site.trust = trust
            self._save()
            return Site.from_dict(site.to_dict())

    def set_login_status(self, site_id: str, status: str) -> Site | None:
        if status not in LOGIN_STATES:
            raise ValueError(f"Unknown login status: {status!r}")
        with self._lock:
            site = self._sites.get(site_id)
            if site is None:
                return None
            now = time.time()
            if status == "ok":
                site.last_ok = now
            elif status == "needs_login" and site.login_status == "ok" and site.last_ok:
                # It signed the user out by itself since it last read fine: from now on it's
                # read in the background twice as often as that (sooner each time it happens).
                gap = (now - site.last_ok) / 60
                least, most = KEEP_ALIVE_MINUTES
                site.keep_alive = int(max(least, min(site.keep_alive or most, gap / 2)))
                log.info("%s signs people out: it's read every %d minutes from now on",
                         site.name, site.keep_alive)  # fmt: skip
            site.login_status = status
            site.last_seen = now
            self._save()
            return Site.from_dict(site.to_dict())

    def rename(self, site_id: str, name: str) -> Site | None:
        """A name the user gives it ("Uni CMS"). Raises ValueError when it's empty or taken."""
        name = " ".join(str(name or "").split())[:MAX_NAME]
        if not name:
            raise ValueError("Give the site a name.")
        with self._lock:
            site = self._sites.get(site_id)
            if site is None:
                return None
            others = (s.name.lower() for s in self._sites.values() if s.id != site_id)
            if name.lower() in others:
                raise ValueError(f"Another site is called {name} already.")
            site.name = name
            self._save()
            return Site.from_dict(site.to_dict())

    def set_watch(self, site_id: str, watch: str) -> Site | None:
        """ "on": Abdoh keeps an eye on the site (its own routine); "off": the user stopped that."""
        if watch not in ("", "on", "off"):
            raise ValueError(f"Unknown watch state: {watch!r}")
        with self._lock:
            site = self._sites.get(site_id)
            if site is None:
                return None
            site.watch = watch
            self._save()
            return Site.from_dict(site.to_dict())

    def set_account(self, site_id: str) -> Site | None:
        """The user has an account here (they signed in in Abdoh's window, or its pages showed a
        way to sign out): a page showing a way in and none out is signed out."""
        with self._lock:
            site = self._sites.get(site_id)
            if site is None:
                return None
            if site.account:
                return Site.from_dict(site.to_dict())
            site.account = True
            log.info("%s: an account of yours (a page of it signed out means signed out)",
                     site.name)  # fmt: skip
            self._save()
            return Site.from_dict(site.to_dict())

    def set_recipe(self, site_id: str, recipe: dict | None) -> Site | None:
        with self._lock:
            site = self._sites.get(site_id)
            if site is None:
                return None
            site.recipe = dict(recipe) if isinstance(recipe, dict) else None
            self._save()
            return Site.from_dict(site.to_dict())

    def remove(self, site_id: str) -> bool:
        with self._lock:
            removed = self._sites.pop(site_id, None)
            if removed is not None:
                self._save()
                return True
            return False

    def clear_session(self, site_id: str = "", profile: str = "") -> bool:
        """Clear a profile's persistent session directory and encrypted backup state."""
        with self._lock:
            site = self._sites.get(site_id) if site_id else None
            prof = _slug(profile or (site.profile if site else "general"), fallback="general")
            pdir = self.profiles_root / prof
            sfile = self.states_root / f"{prof}.bin"
            cleared = False
            if pdir.is_dir():
                shutil.rmtree(pdir, ignore_errors=True)
                cleared = True
            if sfile.is_file():
                try:
                    sfile.unlink()
                    cleared = True
                except OSError:
                    pass
            for s in self._sites.values():
                if s.profile == prof:
                    s.login_status = "unknown"
            self._save()
            return cleared

    def save_encrypted_state(self, profile: str, state: dict) -> Path:
        """Encrypt and persist a portable Playwright `storage_state` snapshot."""
        safe = _slug(profile or "general", fallback="general")
        self.states_root.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(state, separators=(",", ":")).encode("utf-8")
        blob = _encrypt_bytes(raw, self._key_path)
        target = self.states_root / f"{safe}.bin"
        write_bytes(target, blob)
        return target

    def load_encrypted_state(self, profile: str) -> dict | None:
        safe = _slug(profile or "general", fallback="general")
        target = self.states_root / f"{safe}.bin"
        if not target.is_file():
            return None
        try:
            raw = _decrypt_bytes(read_bytes(target), self._key_path)
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            log.warning("Couldn't decrypt browser state for profile %s", safe, exc_info=True)
            return None
