"""Is there a newer Abdoh? Delegates to ``abdoh_core.updates`` with Abdoh's defaults."""

import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from abdoh import __version__
from abdoh_core import updates as _core
from abdoh_core.updates import (
    ALLOWED_DOWNLOAD_HOSTS,
    BREAKAWAY,
    BROKEN,
    CHUNK,
    DAY,
    HELPER,
    LATEST,
    NEW_GROUP,
    NO_WINDOW,
    NOT_AN_INSTALLER,
    REPO,
    UpdateError,
    _matches,
    _valid_sha256,
    download,
    fetch_json,
    is_allowed_download,
    is_newer,
    launch,
    version_tuple,
)

ASSET = "Abdoh-Setup.exe"
STATE = Path.home() / ".abdoh" / "update.json"
FOLDER = Path(tempfile.gettempdir()) / "Abdoh-update"
INSTALLED = _core.installed_exe_path("Abdoh.exe", "Abdoh")
FROM_SOURCE = _core.from_source_message("Abdoh")

__all__ = [
    "ALLOWED_DOWNLOAD_HOSTS",
    "ASSET",
    "BREAKAWAY",
    "BROKEN",
    "CHUNK",
    "DAY",
    "FOLDER",
    "FROM_SOURCE",
    "HELPER",
    "INSTALLED",
    "LATEST",
    "NEW_GROUP",
    "NO_WINDOW",
    "NOT_AN_INSTALLER",
    "REPO",
    "STATE",
    "UpdateError",
    "Updater",
    "_matches",
    "_valid_sha256",
    "check_for_update",
    "download",
    "fetch_json",
    "helper_env",
    "helper_script",
    "is_allowed_download",
    "is_newer",
    "latest_release",
    "launch",
    "version_tuple",
]


def latest_release(fetch=fetch_json, repo: str = REPO) -> dict | None:
    """The latest published release: {"version", "url", "download"}, or None if unknown."""
    return _core.latest_release(fetch=fetch, repo=repo, asset=ASSET)


def check_for_update(
    current: str = __version__,
    fetch=fetch_json,
    state_path: Path = STATE,
    now=time.time,
    force: bool = False,
) -> dict | None:
    """The newer release, if there is one. Asks GitHub at most once a day unless `force`."""
    return _core.check_for_update(
        current=current,
        fetch=fetch,
        state_path=state_path,
        now=now,
        force=force,
        repo=REPO,
        asset=ASSET,
    )


def helper_env(
    setup: Path, folder: Path, exe: Path = INSTALLED, fallback: Path | None = None
) -> dict[str, str]:
    return _core.helper_env(
        setup, folder, exe=exe, fallback=fallback, exe_name="Abdoh.exe", display_name="Abdoh"
    )


def helper_script(
    setup: Path, folder: Path, exe: Path = INSTALLED, fallback: Path | None = None
) -> Path:
    return _core.helper_script(setup, folder, exe=exe, fallback=fallback)


class Updater(_core.Updater):
    def __init__(
        self,
        on_status: Callable[[dict], None] = lambda status: None,
        on_ready: Callable[[], None] = lambda: None,
        folder: Path = FOLDER,
        frozen: bool | None = None,
        fetch=download,
        start=launch,
    ) -> None:
        super().__init__(
            on_status=on_status,
            on_ready=on_ready,
            folder=folder,
            frozen=frozen,
            fetch=fetch,
            start=start,
            display_name="Abdoh",
            exe_name="Abdoh.exe",
            asset_prefix="Abdoh-Setup",
            installed_exe=INSTALLED,
        )
