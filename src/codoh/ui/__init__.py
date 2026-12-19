"""Standalone Codoh desktop UI package (API bridge, pywebview window, tray icon, web assets)."""

from __future__ import annotations

from pathlib import Path

from abdoh_core.autostart import AutostartConfig


def autostart_config(app_dir: Path | None = None) -> AutostartConfig:
    """Standard login-autostart specification for standalone Codoh."""
    state_dir = Path.home() / ".codoh"
    return AutostartConfig(
        task_name="Codoh",
        plist_label="com.abdoh.codoh",
        module="codoh",
        display_name="Codoh",
        state_dir=state_dir,
        app_dir=app_dir,
        description="Codoh — standalone multi-agent coding workbench",
        service_name="codoh",
    )
