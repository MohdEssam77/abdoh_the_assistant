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


def _top_level_selectors(css: str) -> list[str]:
    """The selectors of a stylesheet's rules outside @media and the like, one per comma."""
    import re

    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found, depth, start = [], 0, 0
    for at, char in enumerate(css):
        if char == "{":
            if depth == 0:
                selector = css[start:at].strip()
                if not selector.startswith("@"):
                    found += [" ".join(part.split()) for part in selector.split(",")]
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                start = at + 1
    return found


def test_the_speaker_picker_leaves_the_menus_look_alone():
    # The speaker picker once reused .sheet and .sheet-close: the controls sheet lost its panel and
    # spread over the chat. Each sheet class is styled by one rule, in both apps' phones.
    root = WEB.parents[3]
    for sheets in (
        [WEB / "phone.css"],
        [root / "src" / "codoh" / "phone" / "web" / name for name in ("app.css", "codoh.css")],
    ):
        selectors = [s for path in sheets for s in _top_level_selectors(path.read_text("utf-8"))]
        for name in (".sheet", ".sheet-back", ".sheet-close", ".sheet-head"):
            assert selectors.count(name) == 1, (sheets[0].name, name)
    html = (WEB / "index.html").read_text(encoding="utf-8")
    picker = html[html.index('id="speaker-sheet"') - 40 :][:600]
    assert 'class="pick-back"' in picker and 'class="pick-done"' in picker
