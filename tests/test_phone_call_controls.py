"""The phone's call has a minimize button and a speaker choice."""

from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "phone" / "web"


def test_the_call_can_be_minimized_and_its_speaker_chosen():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    js = (WEB / "phone.js").read_text(encoding="utf-8")
    for ident in ("call-min", "call-speaker", "speaker-sheet", "speaker-list"):
        assert f'id="{ident}"' in html
        assert ident in js
    assert "call.minimized" in js
    # on a phone the sound follows the microphone, so that's what is switched
    assert "changeCallMic" in js and "setSinkId" in js
    ended = js[js.index("function endCall") :][:1600]
    assert '$("#speaker-sheet").hidden = true' in ended


def test_the_end_of_a_turn_is_waited_for_no_longer_than_needed():
    js = (WEB / "phone.js").read_text(encoding="utf-8")
    line = next(line for line in js.splitlines() if line.strip().startswith("endMs:"))
    assert int(line.split(":")[1].split(",")[0]) <= 900
