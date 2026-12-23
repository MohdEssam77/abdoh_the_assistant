"""Photos and drawings in Codoh's Preview (codoh/engine/workspace.py, read_image)."""

import sys
from pathlib import Path, PureWindowsPath

import pytest

from codoh.engine import workspace


@pytest.fixture
def shop(tmp_path):
    (tmp_path / "shop").mkdir()
    return tmp_path / "shop"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shares")
def test_a_text_cant_make_windows_sign_in_at_another_computer(shop, monkeypatch):
    """Only looking at \\\\pc\\share\\x.png sends that computer the user's Windows sign-in."""
    real, looked = Path.resolve, []

    def resolve(self, strict=False):
        looked.append(str(self))
        return Path("C:/nowhere") if str(self).startswith("\\\\") else real(self, strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    for named in ("\\\\evil\\pics\\x.png", "//evil/pics/x.png", "file://///evil/pics/x.png",
                  "\\\\?\\UNC\\evil\\pics\\x.png"):  # fmt: skip
        assert not workspace.read_image(shop, named)["ok"]
        assert not workspace.read_file_preview(shop, named, outside=True)["ok"]
        assert not workspace.read_document(shop, named, outside=True)["ok"]
        assert not workspace.whole_file(shop, named)["ok"]
        assert workspace.stamps(shop, [named], named, outside=True)["file"] == ""
    assert not [path for path in looked if path.startswith("\\\\")]


def test_a_project_on_a_share_is_read_as_before():
    from codoh.engine import git

    nas = PureWindowsPath("//nas/code/shop")
    assert not git.far(PureWindowsPath("//NAS/Code/shop/src/a.py"), nas)
    assert not git.far(PureWindowsPath("src/a.py"), nas)
    assert git.far(PureWindowsPath("//evil/code/a.py"), nas)
