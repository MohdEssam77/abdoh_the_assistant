"""Find my phone (ABDOH_EPIC_13.md, story 176): "ring my phone", "where's my phone?".

Ring: a phone with Abdoh's app open and in front rings loudly until Stop (2 minutes at most);
one without gets a notification, and Abdoh opens Find My on the computer, which can ring it
even on silent. Where: a phone with Location on (its menu) sends where it is when the app
opens or comes to the front; only the latest place is kept (phones.json). Abdoh says how long
ago and near what (OpenStreetMap's reverse geocoding: one request at a time, cached, a plain
"Abdoh" User-Agent), and shows the place on a map in the browser.
"""

import json
import logging
import threading
import time
import urllib.parse
import urllib.request

log = logging.getLogger(__name__)

RING_SECONDS = 120
LOOKING = "Abdoh is looking for your phone."
FIND_MY = "https://www.icloud.com/find"
FIND_ANDROID = "https://www.google.com/android/find"
MAP = "https://www.openstreetmap.org/?mlat={lat:.5f}&mlon={lon:.5f}#map=17/{lat:.5f}/{lon:.5f}"
REVERSE = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "Abdoh"
ROUGH = 500  # metres: farther off than this, the place is "around"

PHONE_OFF = (
    "Using Abdoh from your phone is off, so I can't reach it. Turn it on in Settings, Phone."
)
NO_PHONE = "No phone is paired with Abdoh yet: pair one in Settings, Phone."
NO_PLACE = (
    "I don't know where your phone was: turn on Location in Abdoh's menu on the phone, and it "
    "keeps where it was last."
)

ROADS = ("road", "pedestrian", "footway", "square", "path", "residential")
AREAS = ("neighbourhood", "suburb", "quarter", "city_district", "village", "town", "city",
         "municipality")  # fmt: skip


def place_name(found: dict) -> str:
    """ "Baker Street, Marylebone" from Nominatim's answer ("" if it has nothing)."""
    address = found.get("address") if isinstance(found, dict) else None
    if not isinstance(address, dict):
        return ""
    road = next((str(address[k]) for k in ROADS if address.get(k)), "")
    area = next((str(address[k]) for k in AREAS if address.get(k)), "")
    return ", ".join(p for p in (road, area) if p) or str(found.get("name") or "")


def _fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=8) as response:  # noqa: S310 (https, fixed)
        return json.loads(response.read(200_000).decode("utf-8"))


class Places:
    """Reverse geocoding: a place's name near a point, one request at a time, cached."""

    def __init__(self, fetch=_fetch):
        self._fetch = fetch
        self._lock = threading.Lock()
        self._cache: dict[tuple[float, float], str] = {}

    def name(self, lat: float, lon: float) -> str:
        key = (round(lat, 4), round(lon, 4))  # about 10 metres
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            query = urllib.parse.urlencode({"format": "jsonv2", "lat": f"{lat:.5f}",
                                            "lon": f"{lon:.5f}", "zoom": 17})  # fmt: skip
            try:
                name = place_name(self._fetch(f"{REVERSE}?{query}"))
            except Exception:
                log.warning("Couldn't name the place where the phone was", exc_info=True)
                return ""
            self._cache[key] = name
            return name


def ago(epoch: float, now: float) -> str:
    seconds = max(0, now - (now if epoch is None else epoch))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        minutes = int(seconds // 60)
        return "a minute ago" if minutes == 1 else f"{minutes} minutes ago"
    if seconds < 86400:
        hours = int(seconds // 3600)
        return "an hour ago" if hours == 1 else f"{hours} hours ago"
    days = int(seconds // 86400)
    return "yesterday" if days == 1 else f"{days} days ago"


def _your(name: str) -> str:
    return f"your {name}" if name and name.lower() != "phone" else "your phone"


class Finder:
    """`phones`: devices.Phones; `hub`: the phone hub (None: the phone page is off);
    `open_url`: opens a page in the computer's browser."""

    def __init__(self, phones, hub, open_url, places: Places | None = None, clock=time.time):
        self.phones = phones
        self.hub = hub
        self.open_url = open_url
        self.places = places or Places()
        self._clock = clock

    def _own(self) -> list[dict]:
        return self.phones.own() if self.phones is not None else []

    def ring(self) -> str:
        """Each phone rings, or gets a notification; Find My opens for those that don't ring."""
        if self.hub is None:
            return PHONE_OFF
        phones = self._own()
        if not phones:
            return NO_PHONE
        said, find_my = [], []
        for phone in phones:
            how = self.hub.ring(phone["id"], RING_SECONDS, LOOKING)
            name = _your(phone["name"])
            if how == "ringing":
                said.append(f"Ringing {name}.")
                continue
            find_my.append(phone)
            if how == "notified":
                said.append(f"Abdoh isn't open on {name}, so I sent it a notification.")
            else:
                said.append(f"Abdoh isn't open on {name}, and its notifications are off.")
        if find_my:
            android = all("android" in p["name"].lower() for p in find_my)
            self.open_url(FIND_ANDROID if android else FIND_MY)
            where = "Google's Find My Device" if android else "Find My"
            said.append(f"I opened {where}: it can ring the phone even on silent.")
        log.info("Find my phone: rang %d phone(s), Find My %s", len(phones),
                 "opened" if find_my else "not needed")  # fmt: skip
        return " ".join(said)

    def locate(self, show: bool = True) -> str:
        """Where each phone was last, and whether Abdoh is open on it; the map in the browser."""
        if self.phones is None:
            return PHONE_OFF
        phones = self._own()
        if not phones:
            return NO_PHONE
        known = [p for p in phones if p.get("where")]
        if not known:
            return NO_PLACE
        now = self._clock()
        said = []
        for phone in known:
            where = phone["where"]
            near = self.places.name(where["lat"], where["lon"])
            rough = "around" if where.get("accuracy", 0) > ROUGH else "near"
            place = f"{rough} {near}" if near else "where the map shows"
            name = _your(phone["name"])
            seen = f"{name[0].upper()}{name[1:]} was last seen {ago(where['at'], now)} "
            said.append(seen + place + ".")
            if self.hub is not None and self.hub.here(phone["id"]):
                said.append("Abdoh is open on it right now.")
            elif phone.get("seen"):
                said.append(f"Abdoh was last open on it {ago(phone['seen'], now)}.")
        if show:
            first = known[0]["where"]
            self.open_url(MAP.format(lat=first["lat"], lon=first["lon"]))
        return " ".join(said)

    def find(self) -> str:
        """ "Find my phone": it rings, and where it was last, if it's known."""
        rang = self.ring()
        if rang in (PHONE_OFF, NO_PHONE):
            return rang
        known = [p for p in self._own() if p.get("where")]
        return f"{rang} {self.locate(show=False)}" if known else rang

    def act(self, what: str) -> str:
        """ACTION phone: ring | locate | find."""
        what = str(what or "").strip().lower()
        if what.startswith(("locate", "where")):
            return self.locate()
        if what.startswith("find"):
            return self.find()
        return self.ring()
