"""Start Abdoh at login: Task Scheduler (Windows), LaunchAgent (macOS), systemd unit (Linux)."""

from pathlib import Path

from abdoh.config import DEFAULT_APP_DIR
from abdoh_core import autostart as _core
from abdoh_core.autostart import RUN_KEY, AutostartConfig, python_for_background

TASK_NAME = "Abdoh"
PLIST_LABEL = "com.abdoh.agent"
RUN_ARGS = ["-m", "abdoh", "run", "--minimized"]

CONFIG = AutostartConfig(
    task_name=TASK_NAME,
    plist_label=PLIST_LABEL,
    module="abdoh",
    display_name="Abdoh",
    state_dir=Path.home() / ".abdoh",
    app_dir=DEFAULT_APP_DIR,
    description="Abdoh voice assistant",
    service_name="abdoh",
)

__all__ = [
    "CONFIG",
    "PLIST_LABEL",
    "RUN_ARGS",
    "RUN_KEY",
    "TASK_NAME",
    "install",
    "is_installed",
    "launch_command",
    "plist_path",
    "plist_text",
    "python_for_background",
    "uninstall",
    "unit_path",
    "unit_text",
    "windows_command",
]


def launch_command(show: bool = False) -> list[str]:
    """How to start Abdoh: the built Abdoh.exe, or pythonw -m abdoh. Hidden unless show."""
    return _core.launch_command(CONFIG, show=show)


def windows_command() -> str:
    return _core.windows_command(CONFIG)


def plist_path() -> Path:
    return _core.plist_path(CONFIG)


def plist_text(python: str, app_dir: Path = DEFAULT_APP_DIR) -> str:
    return _core.plist_text(CONFIG, python, app_dir=app_dir)


def unit_path() -> Path:
    return _core.unit_path(CONFIG)


def unit_text(python: str, app_dir: Path = DEFAULT_APP_DIR) -> str:
    return _core.unit_text(CONFIG, python, app_dir=app_dir)


def is_installed() -> bool:
    """Whether Abdoh is set to start at login."""
    return _core.is_installed(CONFIG)


def install() -> str:
    """Install autostart for this OS. Returns a message describing what was done."""
    return _core.install(CONFIG)


def uninstall() -> str:
    """Remove autostart for this OS. Returns a message describing what was done."""
    return _core.uninstall(CONFIG)
