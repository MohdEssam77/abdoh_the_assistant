"""The phone's pages of their own (settings, Add to Siri) must cover the screen."""

from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "phone" / "web"


def test_full_pages_cover_the_screen():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "phone.css").read_text(encoding="utf-8")
    assert 'class="codoh-view settings-view" id="settings-view"' in page
    rule = css.split("\n.codoh-view {", 1)[1].split("}", 1)[0]
    assert "position: fixed" in rule and "background: var(--bg)" in rule
