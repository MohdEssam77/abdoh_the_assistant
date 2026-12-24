"""Web Push notifications for paired phones (RFC 8291 aes128gcm + RFC 8292 VAPID ES256).

- Messages are encrypted for each phone (RFC 8291, aes128gcm).
- Each request is signed with an app-specific ES256 VAPID key pair kept in `push_keys.json`
  (protected with Windows DPAPI on Windows).
- Each phone's subscription is stored on the phone record in `phones.json`, and dropped when
  the push service returns 404/410 or the phone is unpaired.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from abdoh_core.files import keep_aside, read_text, write_atomic
from abdoh_core.text import utf8
from abdoh_core.updates import REPO

log = logging.getLogger(__name__)

KEYS_FILE = "push_keys.json"
# Who sends (RFC 8292's "sub"): the app's public page. Apple turns away a subject that isn't a
# real https: or mailto: address.
SUBJECT = f"https://github.com/{REPO}"
TOKEN_SECONDS = 12 * 3600  # a signature is good for this long (24 h at most)
TTL = 3600  # the push service keeps a message this long for a phone that's off
RECORD_SIZE = 4096
MAX_BODY = 1000
# The push services phones use. Only these: a subscription is an address the app posts to.
PUSH_HOSTS = (
    "push.apple.com",
    "fcm.googleapis.com",
    "android.googleapis.com",
    "push.services.mozilla.com",
    "notify.windows.com",
)
GONE = (404, 410)  # the subscription is gone: forget it


class PushProblem(ValueError):
    """A subscription that can't be used; the message is safe to show."""


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    given = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    call = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    no_ui = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
    if not call(ctypes.byref(given), None, None, None, None, no_ui, ctypes.byref(out)):
        raise OSError("Windows couldn't encrypt or decrypt the push keys")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree(ctypes.cast(out.data, ctypes.c_void_p))


def _protect(data: bytes) -> bytes:
    return _dpapi(data, protect=True) if sys.platform == "win32" else data


def _unprotect(data: bytes) -> bytes:
    return _dpapi(data, protect=False) if sys.platform == "win32" else data


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: str) -> bytes:
    text = str(text or "").strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    """HKDF-SHA-256 with one block (RFC 5869): all Web Push needs."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def _curve():
    from cryptography.hazmat.primitives.asymmetric import ec

    return ec, ec.SECP256R1()


def _public_bytes(key) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _private_from(raw: bytes):
    ec, curve = _curve()
    return ec.derive_private_key(int.from_bytes(raw, "big"), curve)


def encrypt(
    plaintext: bytes,
    ua_public: bytes,
    auth: bytes,
    salt: bytes | None = None,
    private=None,
) -> bytes:
    """`plaintext` encrypted for the phone with public key `ua_public` (65 bytes) and secret
    `auth` (16 bytes), as one aes128gcm record (RFC 8291, 8188)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    ec, curve = _curve()
    private = private or ec.generate_private_key(curve)
    salt = salt or os.urandom(16)
    as_public = _public_bytes(private)
    peer = ec.EllipticCurvePublicKey.from_encoded_point(curve, ua_public)
    shared = private.exchange(ec.ECDH(), peer)
    ikm = _hkdf(auth, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    record = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)  # \x02: the last record
    header = salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public
    return header + record


class PushKeys:
    """The app's own key pair for signing (VAPID): made the first time it's needed, then kept."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._private = None
        self._public = b""

    def _load(self):
        with self._lock:
            if self._private is not None:
                return self._private
            try:
                text = read_text(self.path)  # (held by another program: an error, not new keys)
            except FileNotFoundError:
                text = ""
            try:
                data = json.loads(text or "{}")
                if not data:
                    raw = b""
                elif "private_dpapi" in data:
                    raw = _unprotect(unb64(data["private_dpapi"]))
                else:
                    raw = unb64(data["private"])
                self._private = _private_from(raw) if raw else None
                if raw and "private_dpapi" not in data and sys.platform == "win32":
                    self._save(raw)  # migrate legacy plaintext key to DPAPI
            except (OSError, ValueError, KeyError, TypeError):
                keep_aside(self.path)
                log.warning(
                    "The notification keys were unreadable: made new ones (phones turn "
                    "notifications on again)",
                    exc_info=True,
                )
                self._private = None
            if self._private is None:
                ec, curve = _curve()
                self._private = ec.generate_private_key(curve)
                raw = self._private.private_numbers().private_value.to_bytes(32, "big")
                self._save(raw)
                log.info("Made the keys for notifications on the phone")
            self._public = _public_bytes(self._private)
            return self._private

    def _save(self, raw: bytes) -> None:
        public = b64(_public_bytes(self._private))
        if sys.platform == "win32":
            payload = {"private_dpapi": b64(_protect(raw)), "public": public}
        else:
            payload = {"private": b64(raw), "public": public}
        write_atomic(self.path, json.dumps(payload) + "\n")

    @property
    def public(self) -> str:
        """The public key as the page needs it (applicationServerKey, base64url)."""
        self._load()
        return b64(self._public)

    def sign(self, data: bytes) -> bytes:
        """ES256: the 64-byte r || s of a JWS signature."""
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

        ec, _ = _curve()
        r, s = decode_dss_signature(self._load().sign(data, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def vapid(endpoint: str, keys: PushKeys, now: float, subject: str = SUBJECT) -> str:
    """The Authorization header for a push to `endpoint` (RFC 8292): 'vapid t=<JWT>, k=<key>'."""
    url = urlsplit(endpoint)
    header = b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = {
        "aud": f"{url.scheme}://{url.netloc}",
        "exp": int(now) + TOKEN_SECONDS,
        "sub": subject,
    }
    body = b64(json.dumps(claims, separators=(",", ":")).encode())
    signing = f"{header}.{body}"
    token = f"{signing}.{b64(keys.sign(signing.encode('ascii')))}"
    return f"vapid t={token}, k={keys.public}"


def check_subscription(data) -> dict:
    """A subscription from the page ({'endpoint', 'keys': {'p256dh', 'auth'}}), validated."""
    if not isinstance(data, dict):
        raise PushProblem("That isn't a notification subscription.")
    endpoint = str(data.get("endpoint") or "")
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    url = urlsplit(endpoint)
    host = (url.hostname or "").lower()
    known = any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)
    if url.scheme != "https" or not known or len(endpoint) > 1000:
        raise PushProblem("This phone's notifications come from a service Abdoh doesn't know.")
    try:
        p256dh, auth = unb64(keys.get("p256dh")), unb64(keys.get("auth"))
    except (ValueError, TypeError):
        raise PushProblem("This phone's notification keys weren't readable.") from None
    if len(p256dh) != 65 or p256dh[0] != 4 or len(auth) != 16:
        raise PushProblem("This phone's notification keys weren't readable.")
    return {"endpoint": endpoint, "keys": {"p256dh": b64(p256dh), "auth": b64(auth)}}


def post(url: str, body: bytes, headers: dict, timeout: float = 15.0) -> int:
    """POST to a push service: its HTTP status, or 0 when it couldn't be reached."""
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.info("Couldn't reach the phone's push service: %s", e)
        return 0


def _in_background(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="abdoh-push", daemon=True).start()


class Notifications:
    """Each paired phone's notifications: its subscription and background push delivery."""

    def __init__(
        self,
        phones,
        keys_path: Path,
        post=post,
        clock=time.time,
        run=_in_background,
        subject: str = SUBJECT,
    ):
        self.phones = phones  # devices.Phones
        self.keys = PushKeys(keys_path)
        self._post = post
        self._clock = clock
        self._run = run
        self.subject = subject

    def key(self) -> str:
        return self.keys.public

    def has(self, phone: str) -> bool:
        return self.phones.push_for(phone) is not None

    def subscribe(self, phone: str, subscription) -> None:
        self.phones.set_push(phone, check_subscription(subscription))
        log.info("Notifications are on for a phone")

    def unsubscribe(self, phone: str) -> None:
        if self.phones.set_push(phone, None):
            log.info("Notifications are off for a phone")

    def send(self, phone: str, message: dict, urgency: str = "normal") -> bool:
        """Send {title, body, tag, open, ...} to that phone's notifications (in the background)."""
        subscription = self.phones.push_for(phone)
        if subscription is None:
            return False
        message = {**message, "body": _short(str(message.get("body") or ""))}
        self._run(lambda: self._deliver(phone, subscription, message, urgency))
        return True

    def _deliver(self, phone: str, subscription: dict, message: dict, urgency: str) -> None:
        try:
            keys = subscription["keys"]
            body = encrypt(
                utf8(json.dumps(message, ensure_ascii=False)),
                unb64(keys["p256dh"]),
                unb64(keys["auth"]),
            )
            headers = {
                "Authorization": vapid(
                    subscription["endpoint"], self.keys, self._clock(), subject=self.subject
                ),
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "TTL": str(TTL),
                "Urgency": urgency,
            }
        except Exception:
            log.exception("Couldn't make the notification for the phone")
            return
        status = self._post(subscription["endpoint"], body, headers)
        if status in GONE:
            log.info("The phone's notifications are gone (%d): turned off", status)
            self.phones.set_push(phone, None, only=subscription["endpoint"])
        elif not 200 <= status < 300:
            log.warning("The phone's push service answered %s", status or "nothing")
        else:
            log.info("Sent a notification to the phone (%s)", message.get("tag") or "")


PushStore = Notifications


def _short(text: str) -> str:
    """At most MAX_BODY characters, cut after a whole sentence or line when possible."""
    text = "\n".join(" ".join(line.split()) for line in str(text).splitlines() if line.strip())
    if len(text) <= MAX_BODY:
        return text
    cut = text[: MAX_BODY - 1]
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s)|\n", cut)]
    if ends and ends[-1] > MAX_BODY // 2:
        return cut[: ends[-1]].rstrip() + " …"
    return cut.rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def first_sentence(text: str) -> str:
    """An answer's first sentence, for its notification."""
    text = " ".join(str(text or "").split())
    found = re.match(r"(.+?[.!?])(\s|$)", text)
    return _short(found.group(1) if found else text)
