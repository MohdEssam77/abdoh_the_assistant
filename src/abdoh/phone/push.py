"""Notifications on the phone while its app is closed (Web Push, ABDOH_EPIC_12.md story 158).

The phone's browser gives the page a subscription: an address at its push service (for an
iPhone web.push.apple.com) and two keys. Abdoh sends a message there; the push service wakes the
phone, whose service worker (sw.js) shows it as a notification.

- The message is encrypted for that phone (RFC 8291, aes128gcm): the push service sees that
  something is sent, never what.
- Each request is signed with Abdoh's own key pair (VAPID, RFC 8292, ES256), made once and kept
  in Abdoh's data folder (push_keys.json, a secret like the phones' keys: never sent anywhere,
  never committed). The phone's subscription is tied to its public half.
- Each phone's subscription is kept with the phone in phones.json, and dropped when the push
  service says it's gone (404 or 410) or the phone is unpaired.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from abdoh.config import write_atomic
from abdoh.updates import REPO

log = logging.getLogger(__name__)

KEYS_FILE = "push_keys.json"
# Who sends (RFC 8292's "sub"): the app's public page. Apple turns away a subject that isn't a
# real https: or mailto: address.
SUBJECT = f"https://github.com/{REPO}"
TOKEN_SECONDS = 12 * 3600  # a signature is good for this long (24 h at most)
TTL = 3600  # the push service keeps a message this long for a phone that's off
RECORD_SIZE = 4096
# A notification's text, in characters: room for a whole summary (story 246; a push message
# may hold about 4 KB), and the phone shows the rest when the notification is opened
MAX_BODY = 1000
# The push services phones use. Only these: a subscription is an address Abdoh posts to.
PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "android.googleapis.com",
              "push.services.mozilla.com", "notify.windows.com")  # fmt: skip
GONE = (404, 410)  # the subscription is gone: forget it


class PushProblem(ValueError):
    """A subscription that can't be used; the message is safe to show."""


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
    plaintext: bytes, ua_public: bytes, auth: bytes, salt: bytes | None = None, private=None
) -> bytes:
    """`plaintext` encrypted for the phone with public key `ua_public` (65 bytes) and secret
    `auth` (16 bytes), as one aes128gcm record (RFC 8291, 8188). `salt` and `private` (a key of
    our own, new for every message) are only given by the RFC's test."""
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
    """Abdoh's own key pair for signing (VAPID): made the first time it's needed, then kept."""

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
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if "private_dpapi" in data:
                    from abdoh.claude.chatgpt import _unprotect

                    raw = _unprotect(unb64(data["private_dpapi"]))
                else:
                    raw = unb64(data["private"])
                self._private = _private_from(raw)
                if "private_dpapi" not in data and sys.platform == "win32":
                    self._save(raw)  # migrate legacy plaintext key to DPAPI
            except FileNotFoundError:
                self._private = None
            except (OSError, ValueError, KeyError, TypeError):
                log.warning("The notification keys were unreadable: made new ones (phones turn "
                            "notifications on again)", exc_info=True)  # fmt: skip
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
            from abdoh.claude.chatgpt import _protect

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
    """The Authorization header for a push to `endpoint` (RFC 8292): "vapid t=<JWT>, k=<key>"."""
    url = urlsplit(endpoint)
    header = b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = {"aud": f"{url.scheme}://{url.netloc}", "exp": int(now) + TOKEN_SECONDS,
              "sub": subject}  # fmt: skip
    body = b64(json.dumps(claims, separators=(",", ":")).encode())
    signing = f"{header}.{body}"
    token = f"{signing}.{b64(keys.sign(signing.encode('ascii')))}"
    return f"vapid t={token}, k={keys.public}"


def check_subscription(data) -> dict:
    """A subscription from the page ({"endpoint", "keys": {"p256dh", "auth"}}), checked: an https
    address at a phone's push service, and keys of the right size. Raises PushProblem."""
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
    """Each paired phone's notifications: its subscription (kept with it in phones.json), and
    sending to it. Sending happens in the background: the push service can be slow."""

    def __init__(self, phones, keys_path: Path, post=post, clock=time.time, run=_in_background):
        self.phones = phones  # devices.Phones
        self.keys = PushKeys(keys_path)
        self._post = post
        self._clock = clock
        self._run = run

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
        """Send {title, body, tag, open, ...} to that phone's notifications (in the background).
        False when it has none."""
        subscription = self.phones.push_for(phone)
        if subscription is None:
            return False
        message = {**message, "body": _short(str(message.get("body") or ""))}
        self._run(lambda: self._deliver(phone, subscription, message, urgency))
        return True

    def _deliver(self, phone: str, subscription: dict, message: dict, urgency: str) -> None:
        try:
            keys = subscription["keys"]
            body = encrypt(json.dumps(message, ensure_ascii=False).encode("utf-8"),
                           unb64(keys["p256dh"]), unb64(keys["auth"]))  # fmt: skip
            headers = {
                "Authorization": vapid(subscription["endpoint"], self.keys, self._clock()),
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


def _short(text: str) -> str:
    """At most MAX_BODY characters, cut after a whole sentence (or line) when one ends late
    enough, else at a word. Lines stay lines (a digest's)."""
    import re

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
    import re

    text = " ".join(str(text or "").split())
    found = re.match(r"(.+?[.!?])(\s|$)", text)
    return _short(found.group(1) if found else text)
