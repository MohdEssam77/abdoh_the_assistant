import re
from pathlib import Path

import pytest

from abdoh.updates import ASSET, REPO

DOCS = Path(__file__).resolve().parents[1] / "docs"
# Each app's page, the installer it offers, and the other app's page it links to
PAGES = {
    "abdoh": (DOCS / "index.html", ASSET, "codoh/"),
    "codoh": (DOCS / "codoh" / "index.html", "Codoh-Setup.exe", "../"),
}


@pytest.fixture(params=PAGES)
def app(request):
    return request.param


@pytest.fixture
def page(app):
    return PAGES[app][0].read_text(encoding="utf-8")


def test_downloads_come_from_the_same_repo_as_the_update_check(app, page):
    assert f'const REPO = "{REPO}";' in page
    assert f"https://github.com/{REPO}/releases/latest/download/{PAGES[app][1]}" in page


def test_no_external_scripts_or_styles(page):
    assert not re.search(r"<script[^>]+src=", page)
    assert not re.search(r'<link[^>]+rel="stylesheet"', page)


def test_every_local_file_it_uses_exists(app, page):
    # "favicon.svg?v=2": the file is favicon.svg (the query only makes browsers fetch it again)
    refs = [r.split("?")[0] for r in re.findall(r'(?:src|srcset|href)="([^"#:]+)"', page)]
    local = [r for r in refs if not r.startswith(("http", "./", "/"))]
    assert {"favicon.svg", "app-light.png", "app-dark.png", PAGES[app][2]} <= set(local)
    for ref in local:
        file = PAGES[app][0].parent / ref
        assert (file / "index.html" if ref.endswith("/") else file).is_file(), ref
    assert (DOCS / ".nojekyll").is_file()  # GitHub Pages serves the files as they are


def test_it_says_the_app_is_not_anthropics(page):
    assert "isn't made by, affiliated with or endorsed by Anthropic" in page


def test_abdohs_page_says_what_works_with_claudes_free_plan():
    assert "free plan" in PAGES["abdoh"][0].read_text(encoding="utf-8").lower()


def test_the_readme_links_both_pages():
    readme = (DOCS.parent / "README.md").read_text(encoding="utf-8")
    owner, name = REPO.lower().split("/")
    assert f"(https://{owner}.github.io/{name}/)" in readme
    assert f"(https://{owner}.github.io/{name}/codoh/)" in readme
