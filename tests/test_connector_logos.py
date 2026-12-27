"""Every service Abdoh offers to connect has its real logo, as Claude and Gemini do (story 305B)."""

from __future__ import annotations

import re

from abdoh import connectors as cn
from abdoh_core.web import SHARED_WEB_DIR

LOGOS = (SHARED_WEB_DIR / "logos.js").read_text(encoding="utf-8")
WEB = SHARED_WEB_DIR.parents[1] / "abdoh" / "ui" / "web"


def brands() -> dict[str, str]:
    block = re.search(r"const BRANDS = \{(.*?)\};", LOGOS, re.S).group(1)
    return dict(re.findall(r'"?([\w-]+)"?: "(\w+)"', block))


def test_every_catalog_connector_and_google_has_a_logo():
    known = brands()
    for kind in [*cn.CATALOG, cn.Kind("google", "Google", "", "none")]:
        key = known.get(kind.id)
        assert key, f"{kind.id} has no logo"
        assert re.search(rf"\n    {key}: \"<svg viewBox=\\\"0 0 24 24\\\"", LOGOS), key
    assert cn.CUSTOM.id not in known  # Custom keeps its letter


def test_abdohs_window_loads_the_logos_before_the_pages_that_use_them():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script src="([^"]+)"', page)
    assert scripts.index("logos.js") < scripts.index("browser.js") < scripts.index("connectors.js")
    assert "Logos.brand(" in (WEB / "connectors.js").read_text(encoding="utf-8")


def test_moneo_added_as_custom_has_its_own_logo():
    assert 'const OWN = { moneo: "moneo" };' in LOGOS
    assert re.search(r"\n    moneo: \"<svg viewBox=\\\"0 0 24 24\\\"", LOGOS)
    for page in ("connectors.js", "browser.js"):  # both give the name
        assert re.search(r"Logos\.brand\([^)]*\.name\)", (WEB / page).read_text(encoding="utf-8"))
