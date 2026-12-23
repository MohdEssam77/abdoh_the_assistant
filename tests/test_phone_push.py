"""Notifications on the phone while its app is closed (ABDOH_EPIC_12.md story 158): the
encryption (RFC 8291's own example), the signature (RFC 8292), the subscriptions kept and
dropped, and which events send one. No network: the push service is faked."""

import json

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from test_phone import Clock, call, make_app, make_hub, paired

from abdoh.phone import push as pushing
from abdoh.phone.devices import Phones
from abdoh.phone.hub import AWAY_SECONDS
from abdoh.phone.push import (
    SUBJECT,
    Notifications,
    PushKeys,
    PushProblem,
    b64,
    check_subscription,
    encrypt,
    first_sentence,
    unb64,
    vapid,
)

# RFC 8291, Appendix A
RFC = {
    "plaintext": "V2hlbiBJIGdyb3cgdXAsIEkgd2FudCB0byBiZSBhIHdhdGVybWVsb24",
    "as_private": "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
    "ua_public": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpk"
    "NtoIAiw4",
    "salt": "DGv6ra1nlYgDCS1FRnbzlw",
    "auth": "BTBZMqHH6r4Tts7J_aSIgg",
    "message": "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYL"
    "ocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQe"
    "xSgSxsj_Qulcy4a-fN",
}


def test_the_encryption_is_rfc_8291s_example():
    private = pushing._private_from(unb64(RFC["as_private"]))
    message = encrypt(unb64(RFC["plaintext"]), unb64(RFC["ua_public"]), unb64(RFC["auth"]),
                      salt=unb64(RFC["salt"]), private=private)  # fmt: skip
    assert b64(message) == RFC["message"]


def decrypt(message: bytes, ua_private, auth: bytes) -> bytes:
    """What the phone does with it (RFC 8291 from the other side)."""
    salt, as_public = message[:16], message[21:86]
    assert int.from_bytes(message[16:20], "big") == 4096 and message[20] == 65
    ua_public = pushing._public_bytes(ua_private)
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public)
    shared = ua_private.exchange(ec.ECDH(), peer)
    ikm = pushing._hkdf(auth, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = pushing._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = pushing._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, message[86:], None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


class Phone:
    """A phone's browser: its own keys and a subscription at Apple's push service."""

    def __init__(self, endpoint="https://web.push.apple.com/QGuQyavXutnMH"):
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.subscription = {
            "endpoint": endpoint,
            "keys": {"p256dh": b64(pushing._public_bytes(self.private)), "auth": b64(self.auth)},
            "expirationTime": None,
        }


class PushService:
    """The push service, faked: what was posted, and what it answers."""

    def __init__(self, status=201):
        self.status = status
        self.sent = []

    def __call__(self, url, body, headers):
        self.sent.append((url, body, headers))
        return self.status


def make_push(tmp_path, status=201):
    phones = Phones(tmp_path / "phones.json")
    service = PushService(status)
    notes = Notifications(phones, tmp_path / "push_keys.json", post=service,
                          clock=lambda: 1_700_000_000, run=lambda work: work())  # fmt: skip
    return phones, service, notes


def test_the_keys_are_made_once_and_kept(tmp_path):
    import sys

    keys = PushKeys(tmp_path / "push_keys.json")
    assert not (tmp_path / "push_keys.json").exists()  # not until they're needed
    public = keys.public
    assert len(unb64(public)) == 65 and unb64(public)[0] == 4
    saved = json.loads((tmp_path / "push_keys.json").read_text())
    assert saved["public"] == public
    if sys.platform == "win32":
        assert "private_dpapi" in saved and "private" not in saved
    else:
        assert len(unb64(saved["private"])) == 32
    assert PushKeys(tmp_path / "push_keys.json").public == public  # after a restart
    # Legacy plaintext push_keys.json still loads cleanly (and migrates on Windows)
    legacy = tmp_path / "legacy_push_keys.json"
    legacy.write_text(json.dumps({"private": RFC["as_private"], "public": "ignored"}))
    legacy_pub = PushKeys(legacy).public
    assert len(unb64(legacy_pub)) == 65
    if sys.platform == "win32":
        assert "private_dpapi" in json.loads(legacy.read_text())
    (tmp_path / "push_keys.json").write_text("{broken")
    assert PushKeys(tmp_path / "push_keys.json").public != public  # unreadable: new ones
    assert list(tmp_path.glob("push_keys.json.damaged-*"))


def test_keys_another_program_holds_are_never_replaced(tmp_path, monkeypatch):
    """New keys would end the notifications of every phone, without a word."""
    path = tmp_path / "push_keys.json"
    public = PushKeys(path).public

    def held(self):
        raise PermissionError("in use")

    with monkeypatch.context() as during:
        during.setattr("abdoh_core.files.READ_WAITS", ())
        during.setattr(type(path), "read_bytes", held)
        during.setattr(type(path), "read_text", lambda self, **kw: held(self))
        keys = PushKeys(path)
        with pytest.raises(OSError):
            _ = keys.public
    assert keys.public == public


def test_the_vapid_header_is_signed_by_abdohs_key(tmp_path):
    keys = PushKeys(tmp_path / "push_keys.json")
    header = vapid("https://web.push.apple.com/QGuQyavXutnMH?x=1", keys, now=1_700_000_000)
    assert header.startswith("vapid t=") and header.endswith(f", k={keys.public}")
    token = header[len("vapid t=") : header.index(", k=")]
    head, claims, signature = token.split(".")
    assert json.loads(unb64(head)) == {"typ": "JWT", "alg": "ES256"}
    assert json.loads(unb64(claims)) == {
        "aud": "https://web.push.apple.com",
        "exp": 1_700_000_000 + 12 * 3600,
        "sub": SUBJECT,
    }
    assert SUBJECT.startswith("https://")  # Apple turns away anything but https: or mailto:
    raw = unb64(signature)
    assert len(raw) == 64  # JWS: r || s, not DER
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(keys.public))
    public.verify(der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))  # raises if not


def test_a_notification_reaches_the_phone_encrypted(tmp_path):
    phones, service, notes = make_push(tmp_path)
    key = phones.pair(phones.new_code(), "iPhone")
    phone_id = phones.check(key)["id"]
    phone = Phone()
    assert notes.send(phone_id, {"title": "Abdoh", "body": "Hi"}) is False  # none yet
    notes.subscribe(phone_id, phone.subscription)
    assert notes.has(phone_id)
    assert notes.send(phone_id, {"title": "Abdoh", "body": "It's 4 degrees.", "tag": "answer",
                                 "open": "chat"}, "high")  # fmt: skip
    url, body, headers = service.sent[-1]
    assert url == phone.subscription["endpoint"]
    assert headers["Content-Encoding"] == "aes128gcm" and headers["Urgency"] == "high"
    assert headers["Authorization"].startswith("vapid t=") and int(headers["TTL"]) > 0
    assert b"degrees" not in body  # the push service never sees what
    got = json.loads(decrypt(body, phone.private, phone.auth))
    assert got == {"title": "Abdoh", "body": "It's 4 degrees.", "tag": "answer", "open": "chat"}


def test_subscriptions_are_kept_with_the_phone_and_removed(tmp_path):
    phones, service, notes = make_push(tmp_path)
    key = phones.pair(phones.new_code(), "iPhone")
    phone_id = phones.check(key)["id"]
    phone = Phone()
    notes.subscribe(phone_id, phone.subscription)
    again = Phones(tmp_path / "phones.json")  # after a restart
    assert again.push_for(phone_id)["endpoint"] == phone.subscription["endpoint"]
    assert "push" not in again.list()[0]  # never shown with the phones
    notes.unsubscribe(phone_id)
    assert not notes.has(phone_id)
    notes.subscribe(phone_id, phone.subscription)
    phones.remove(phone_id)  # unpaired: its notifications go with it
    assert "push" not in (tmp_path / "phones.json").read_text()
    assert notes.send(phone_id, {"title": "Abdoh"}) is False


@pytest.mark.parametrize("status", [404, 410])
def test_a_dropped_subscription_is_forgotten(tmp_path, status):
    phones, service, notes = make_push(tmp_path, status=status)
    phone_id = phones.check(phones.pair(phones.new_code()))["id"]
    notes.subscribe(phone_id, Phone().subscription)
    notes.send(phone_id, {"title": "Abdoh", "body": "Hi"})
    assert not notes.has(phone_id)
    assert notes.send(phone_id, {"title": "Abdoh", "body": "Hi"}) is False
    assert len(service.sent) == 1


def test_only_the_dropped_subscription_is_forgotten(tmp_path):
    """The phone made a new one while the old one was being sent to: the new one stays."""
    phones, service, notes = make_push(tmp_path, status=410)
    phone_id = phones.check(phones.pair(phones.new_code()))["id"]
    old, new = Phone("https://web.push.apple.com/old"), Phone("https://web.push.apple.com/new")
    notes.subscribe(phone_id, old.subscription)
    sending = []
    notes._run = sending.append  # held back
    notes.send(phone_id, {"title": "Abdoh"})
    notes.subscribe(phone_id, new.subscription)
    sending[0]()
    assert phones.push_for(phone_id)["endpoint"].endswith("/new")


def test_other_failures_keep_the_subscription(tmp_path):
    for status in (0, 500, 429, 403):
        phones, service, notes = make_push(tmp_path, status=status)
        phone_id = phones.check(phones.pair(phones.new_code()))["id"]
        notes.subscribe(phone_id, Phone().subscription)
        notes.send(phone_id, {"title": "Abdoh"})
        assert notes.has(phone_id), status
        (tmp_path / "phones.json").unlink()


def test_only_real_push_services_and_real_keys():
    good = Phone().subscription
    assert check_subscription(good)["endpoint"] == good["endpoint"]
    for endpoint in ("https://fcm.googleapis.com/fcm/send/abc",
                     "https://updates.push.services.mozilla.com/wpush/v2/abc",
                     "https://wns2-par02p.notify.windows.com/w/?token=abc"):  # fmt: skip
        assert check_subscription({**good, "endpoint": endpoint})
    for endpoint in ("http://web.push.apple.com/x", "https://127.0.0.1/x", "https://evil.com/x",
                     "https://web.push.apple.com.evil.com/x", "https://localhost:47811/api/stop",
                     "file:///c:/x", "", "https://notapple.com/push.apple.com"):  # fmt: skip
        with pytest.raises(PushProblem):
            check_subscription({**good, "endpoint": endpoint})
    for keys in (
        {},
        {"p256dh": "AAAA", "auth": good["keys"]["auth"]},
        {"p256dh": good["keys"]["p256dh"], "auth": "AAAA"},
        {"p256dh": 3, "auth": None},
    ):
        with pytest.raises(PushProblem):
            check_subscription({**good, "keys": keys})
    for bad in (None, "x", [], {"endpoint": good["endpoint"]}):
        with pytest.raises(PushProblem):
            check_subscription(bad)


def test_the_first_sentence():
    assert first_sentence("It's 4 degrees. Take an umbrella.") == "It's 4 degrees."
    assert first_sentence("Done") == "Done"
    long = "word " * 300
    assert len(first_sentence(long)) <= 1000 and first_sentence(long).endswith("…")


def test_a_long_body_ends_after_a_whole_sentence():
    """Story 246: a routine's summary comes whole; a very long one ends after a sentence."""
    from abdoh.phone.push import MAX_BODY, _short

    whole = "New in Watch CMS: Theory: Sheet 8, Sheet 9 and Script. Due soon: Sheet 7."
    assert _short(whole) == whole
    long = " ".join(f"Sentence number {n} says something." for n in range(60))
    cut = _short(long)
    assert len(cut) <= MAX_BODY + 2 and cut.endswith("something. …")
    assert _short("- one\n- two") == "- one\n- two"  # a digest's lines stay lines


# ----- what sends one (the hub) -----


class FakePush:
    def __init__(self):
        self.sent = []

    def send(self, phone, message, urgency="normal"):
        self.sent.append((phone, message, urgency))
        return True


def away_hub(**kw):
    """A hub whose phone "p1" polled once, long ago: its app is closed."""
    clock = Clock()
    push = FakePush()
    bus, hub = make_hub(clock=clock, push=push, **kw)
    hub.events(0, wait=0, phone="p1")
    clock.now += AWAY_SECONDS + 1
    return bus, hub, push, clock


def answered(hub, text="weather?", reply="It's 4 degrees. Take an umbrella.", phone="p1"):
    hub.ask(text, phone=phone)
    hub.take("history", f"You (phone): {text}")
    hub.take("phone_say", reply)
    hub.take("history", f"Abdoh: {reply}")
    hub.take("phone_done", None)


def test_the_answer_is_notified_when_the_app_is_closed():
    bus, hub, push, clock = away_hub()
    answered(hub)
    assert push.sent == [("p1", {"title": "Abdoh", "body": "It's 4 degrees.", "tag": "answer",
                                 "open": "chat"}, "normal")]  # fmt: skip


def test_nothing_is_notified_while_the_page_is_open():
    clock = Clock()
    push = FakePush()
    bus, hub = make_hub(clock=clock, push=push)
    hub.events(0, wait=0, phone="p1")  # it just asked for events
    answered(hub)
    assert push.sent == []
    clock.now += AWAY_SECONDS - 2  # between two polls
    answered(hub)
    assert push.sent == []
    hub._polls["p1"] = 1  # a long poll waiting right now
    clock.now += 60
    answered(hub)
    assert push.sent == []


def test_in_the_background_it_is_notified_at_once():
    clock = Clock()
    push = FakePush()
    bus, hub = make_hub(clock=clock, push=push)
    hub.events(0, wait=0, phone="p1")
    hub.presence("p1", False)  # the page said it went to the background
    answered(hub)
    assert len(push.sent) == 1
    hub.presence("p1", True)
    answered(hub)
    assert len(push.sent) == 1
    hub.events(0, wait=0, phone="p1", hidden=True)  # its poll says it's in the background
    answered(hub)
    assert len(push.sent) == 2
    hub.events(0, wait=0, phone="p1")  # ... and back
    answered(hub)
    assert len(push.sent) == 2


def test_a_question_is_notified_instead_of_the_answer():
    bus, hub, push, clock = away_hub()
    hub.ask("shut down", phone="p1")
    hub.take("history", "You (phone): shut down")
    hub.take("history", "Abdoh: Shut down the computer now?")
    hub.take("phone_question", "Shut down the computer now?")
    hub.take("phone_done", None)
    assert [(m["title"], m["body"], u) for _, m, u in push.sent] == [
        ("Abdoh asks", "Shut down the computer now?", "high")]  # fmt: skip


def test_a_file_sent_later_is_notified(tmp_path):
    bus, hub, push, clock = away_hub()
    pdf = tmp_path / "Board.pdf"
    pdf.write_bytes(b"%PDF")
    hub.take("phone_file", {"path": str(pdf), "for": "p1"})  # the board's PDF, after its turn
    assert push.sent[-1][1]["title"] == "Abdoh sent you a file"
    assert push.sent[-1][1]["body"] == "Board.pdf"
    hub.ask("send me the board", phone="p1")
    hub.take("history", "You (phone): send me the board")
    hub.take("phone_file", {"path": str(pdf)})  # during its answer: the answer says it
    hub.take("history", "Abdoh: I sent you the PDF.")
    hub.take("phone_done", None)
    assert [m["title"] for _, m, _ in push.sent] == ["Abdoh sent you a file", "Abdoh"]


def test_other_phones_and_the_laptop_get_none():
    bus, hub, push, clock = away_hub()
    hub.take("history", "You: what time is it?")  # asked on the laptop
    hub.take("history", "Abdoh: It's 5 PM.")
    answered(hub, phone="p2")  # a phone that never opened the app here: no subscription asked
    assert [p for p, _, _ in push.sent] == ["p2"]  # the hub asks; Notifications knows who has one


def test_without_notifications_nothing_breaks():
    bus, hub = make_hub()
    answered(hub)
    assert hub.notify("p1", {"title": "x"}) is False


# ----- the page's routes -----


def test_turning_notifications_on_and_off(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    service = PushService()
    hub.push = Notifications(phones, tmp_path / "push_keys.json", post=service,
                             run=lambda work: work())  # fmt: skip
    key = paired(app, phones)
    response, data = call(app, "GET", "/api/push", key)
    assert data["ok"] and data["on"] is False and len(unb64(data["key"])) == 65
    phone = Phone()
    response, data = call(app, "POST", "/api/push", key, {"subscription": phone.subscription})
    assert response.status == 200 and data["on"] is True
    assert call(app, "GET", "/api/push", key)[1]["on"] is True
    bad = {**phone.subscription, "endpoint": "https://evil.com/x"}
    response, data = call(app, "POST", "/api/push", key, {"subscription": bad})
    assert response.status == 400 and "service" in data["error"]
    assert call(app, "GET", "/api/push", key)[1]["on"] is True  # the good one stays
    response, data = call(app, "POST", "/api/push", key, {"off": True})
    assert data["on"] is False and call(app, "GET", "/api/push", key)[1]["on"] is False
    assert call(app, "GET", "/api/push")[0].status == 401
    assert call(app, "DELETE", "/api/push", key)[0].status == 405


def test_the_page_says_when_it_goes_to_the_background(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    phone_id = phones.list()[0]["id"]
    hub.take("history", "You: hi")  # so the long poll below has something: no waiting
    call(app, "GET", "/api/events?after=0", key)
    assert call(app, "POST", "/api/presence", key, {"visible": False})[1]["ok"]
    assert not hub.here(phone_id)
    call(app, "POST", "/api/presence", key, {"visible": True})
    assert hub.here(phone_id)
    assert call(app, "POST", "/api/presence", None, {"visible": False})[0].status == 401


def test_no_notifications_here(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    response, data = call(app, "GET", "/api/push", key)
    assert response.status == 400 and data["error"]


def test_the_service_has_notifications(tmp_path):
    from abdoh.config import Config
    from abdoh.events import Bus
    from abdoh.phone.server import PhoneService

    service = PhoneService(Config(app_dir=tmp_path), Bus(ui_attached=False),
                           server_class=lambda app, port: None)  # fmt: skip
    assert service.hub.push is service.push and service.push.phones is service.phones
    assert service.push.keys.path == tmp_path / "push_keys.json"


def test_a_routines_news_is_a_notification_and_a_note_with_its_title():
    """Story 246: what a watch found reaches the phone whole, as a note, not an alarm."""
    bus, hub, push, clock = away_hub()
    text = "New in Watch CMS: Theory: Sheet 8, Sheet 9 and Script."
    hub.take("phone_notify", {"title": "3 new in Watch CMS", "text": text, "for": "p1",
                              "tag": "routine-r1"})  # fmt: skip
    assert push.sent == [("p1", {"title": "3 new in Watch CMS", "body": text,
                                 "tag": "routine-r1", "open": "chat"}, "normal")]  # fmt: skip
    notes = [e for e in hub.events(0, wait=0)["events"] if e["type"] == "note"]
    assert notes[-1]["text"] == f"3 new in Watch CMS: {text}"
