"""abdoh_core/web/when.js: a day and a time, typed the way you'd say it."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")

# It's Tuesday 29 December 2026, 15:10; tomorrow at 8 is what's chosen.
SAID = {
    "tomorrow 9": "2026-12-30T09:00",
    "tomorrow": "2026-12-30T08:00",
    "tomorrow morning at 8": "2026-12-30T08:00",
    "tomorrow evening 7": "2026-12-30T19:00",
    "5": "2026-12-29T17:00",
    "9": "2026-12-29T21:00",
    "09": "2026-12-30T09:00",
    "930": "2026-12-30T09:30",
    "18:30": "2026-12-29T18:30",
    "9.30": "2026-12-30T09:30",
    "9 pm": "2026-12-29T21:00",
    "12am": "2026-12-30T00:00",
    "fri 14:30": "2027-01-01T14:30",
    "tue 16": "2026-12-29T16:00",
    "tue 14": "2027-01-05T14:00",
    "next tuesday 7": "2027-01-05T07:00",
    "3 jan 5pm": "2027-01-03T17:00",
    "jan 3rd at 9:15": "2027-01-03T09:15",
    "3.1. 14:30": "2027-01-03T14:30",
    "3.1.2027": "2027-01-03T08:00",
    "2027-01-13T09:00": "2027-01-13T09:00",
    "in 2 hours": "2026-12-29T17:10",
    "in 1h 30m": "2026-12-29T16:40",
    "in half an hour": "2026-12-29T15:40",
    "in 3 days": "2027-01-01T15:10",
    "tonight": "2026-12-29T20:00",
    "morgen 18 Uhr": "2026-12-30T18:00",
    "morgen früh": "2026-12-30T09:00",
    "übermorgen 7:45": "2026-12-31T07:45",
    "3 Januar 2027 9 Uhr 30": "2027-01-03T09:30",
    "in einer Stunde": "2026-12-29T16:10",
    "tomorow 9": "2026-12-30T09:00",
    "tommorrow at 9 pls": "2026-12-30T09:00",
    "firday 14:30": "2027-01-01T14:30",
    "wendsday 7": "2026-12-30T07:00",
    "in 2 huors": "2026-12-29T17:10",
    "in hlaf an hour": "2026-12-29T15:40",
    "morgn 9": "2026-12-30T09:00",
    "3 janury 5pm": "2027-01-03T17:00",
    "soon": None,  # not noon
    "juny 3": None,  # June or July
    "last friday 9": None,
    "not friday 9": None,
    "30.2.": None,
    "25:00": None,
    "blah": None,
    "": None,
}
DAYS = {"1 dec": "2026-12-01", "31 dec": "2025-12-31", "monday": "2026-12-28",
        "yesterday": "2026-12-28", "3.12.": "2026-12-03", "today": "2026-12-29"}  # fmt: skip


def read(words: list[str], **options) -> list:
    code = f"""
const W = require({json.dumps(str(SHARED_WEB_DIR / "when.js"))}), o = {json.dumps(options)};
const now = new Date(2026, 11, 29, 15, 10), base = new Date(2026, 11, 30, 8, 0);
const said = (t) => {{ const d = W.read(t, {{ now, base, ...o }}); return d && W.iso(d, o.day); }};
console.log(JSON.stringify({json.dumps(words)}.map(said)));"""
    done = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_time_in_words():
    assert dict(zip(SAID, read(list(SAID)), strict=True)) == SAID


def test_a_day_in_words_that_is_behind_us():
    assert dict(zip(DAYS, read(list(DAYS), day=True, past=True), strict=True)) == DAYS


def test_which_comes_first_with_slashes():
    assert read(["3/1 9am"]) == ["2027-01-03T09:00"]
    assert read(["3/1 9am"], monthFirst=True) == ["2027-03-01T09:00"]
