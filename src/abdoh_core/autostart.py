"""Parameterized login autostart: Task Scheduler / Run key (Windows), LaunchAgent (macOS),
systemd user unit (Linux)."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


@dataclass(frozen=True)
class AutostartConfig:
    task_name: str
    plist_label: str
    module: str
    display_name: str
    state_dir: Path
    app_dir: Path | None = None
    description: str = ""
    service_name: str = ""

    @property
    def run_args(self) -> list[str]:
        return ["-m", self.module, "run", "--minimized"]

    @property
    def unit_name(self) -> str:
        return self.service_name or self.module

    @property
    def unit_description(self) -> str:
        return self.description or self.display_name


def python_for_background() -> str:
    """pythonw.exe on Windows (no console window), else the current interpreter."""
    exe = Path(sys.executable)
    if sys.platform == "win32":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            return str(pythonw)
    return str(exe)


def launch_command(cfg: AutostartConfig, show: bool = False) -> list[str]:
    """How to start the app: the frozen executable, or ``pythonw -m <module>``."""
    args = ["run", "--show"] if show else ["run", "--minimized"]
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [python_for_background(), "-m", cfg.module, *args]


def windows_command(cfg: AutostartConfig) -> str:
    return subprocess.list2cmdline(launch_command(cfg))


def plist_path(cfg: AutostartConfig) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{cfg.plist_label}.plist"


def plist_text(cfg: AutostartConfig, python: str, app_dir: Path | None = None) -> str:
    workdir = app_dir if app_dir is not None else (cfg.app_dir or cfg.state_dir)
    args = "\n".join(f"    <string>{a}</string>" for a in [python, *cfg.run_args])
    log = Path(cfg.state_dir) / "launchd.log"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{cfg.plist_label}</string>
  <key>ProgramArguments</key>
  <array>
{args}
  </array>
  <key>WorkingDirectory</key>
  <string>{workdir}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <dict>
    <key>SuccessfulExit</key>
    <false/>
  </dict>
  <key>StandardOutPath</key>
  <string>{log}</string>
  <key>StandardErrorPath</key>
  <string>{log}</string>
</dict>
</plist>
"""


def unit_path(cfg: AutostartConfig) -> Path:
    return Path.home() / ".config" / "systemd" / "user" / f"{cfg.unit_name}.service"


def unit_text(cfg: AutostartConfig, python: str, app_dir: Path | None = None) -> str:
    workdir = app_dir if app_dir is not None else (cfg.app_dir or cfg.state_dir)
    command = " ".join([python, *cfg.run_args])
    return f"""[Unit]
Description={cfg.unit_description}
After=graphical-session.target

[Service]
WorkingDirectory={workdir}
ExecStart={command}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(cmd, capture_output=True, text=True, creationflags=flags, timeout=30)


def is_installed(cfg: AutostartConfig) -> bool:
    """Whether the app is set to start at login."""
    if sys.platform == "win32":
        if _run(["schtasks", "/Query", "/TN", cfg.task_name]).returncode == 0:
            return True
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                winreg.QueryValueEx(key, cfg.task_name)
            return True
        except FileNotFoundError:
            return False
    return (plist_path(cfg) if sys.platform == "darwin" else unit_path(cfg)).exists()


def install(cfg: AutostartConfig) -> str:
    """Install autostart for this OS. Returns a message describing what was done."""
    python = python_for_background()
    if sys.platform == "win32":
        cmd = windows_command(cfg)
        result = _run(
            ["schtasks", "/Create", "/TN", cfg.task_name, "/TR", cmd,
             "/SC", "ONLOGON", "/RL", "LIMITED", "/F"]
        )  # fmt: skip
        if result.returncode == 0:
            return f'Installed Task Scheduler task "{cfg.task_name}" (runs at logon).'
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, cfg.task_name, 0, winreg.REG_SZ, cmd)
        return (
            "Task Scheduler needs admin rights here "
            f"({result.stderr.strip() or result.stdout.strip()}), so {cfg.display_name} was added "
            "to your user's startup programs instead (HKCU Run key)."
        )
    if sys.platform == "darwin":
        path = plist_path(cfg)
        path.parent.mkdir(parents=True, exist_ok=True)
        Path(cfg.state_dir).mkdir(parents=True, exist_ok=True)
        path.write_text(plist_text(cfg, python), encoding="utf-8")
        _run(["launchctl", "unload", str(path)])
        result = _run(["launchctl", "load", "-w", str(path)])
        if result.returncode != 0:
            raise RuntimeError(f"launchctl load failed: {result.stderr.strip()}")
        return f"Installed LaunchAgent {path}."
    path = unit_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(cfg, python), encoding="utf-8")
    _run(["systemctl", "--user", "daemon-reload"])
    result = _run(["systemctl", "--user", "enable", "--now", cfg.unit_name])
    if result.returncode != 0:
        raise RuntimeError(f"systemctl enable failed: {result.stderr.strip()}")
    return f"Installed systemd user service {path}."


def uninstall(cfg: AutostartConfig) -> str:
    """Remove autostart for this OS. Returns a message describing what was done."""
    if sys.platform == "win32":
        removed = []
        if _run(["schtasks", "/Delete", "/TN", cfg.task_name, "/F"]).returncode == 0:
            removed.append("Task Scheduler task")
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, cfg.task_name)
            removed.append("startup entry")
        except FileNotFoundError:
            pass
        return f"Removed {' and '.join(removed)}." if removed else "Autostart was not installed."
    if sys.platform == "darwin":
        path = plist_path(cfg)
        if not path.exists():
            return "Autostart was not installed."
        _run(["launchctl", "unload", "-w", str(path)])
        path.unlink()
        return f"Removed {path}."
    path = unit_path(cfg)
    if not path.exists():
        return "Autostart was not installed."
    _run(["systemctl", "--user", "disable", "--now", cfg.unit_name])
    path.unlink()
    _run(["systemctl", "--user", "daemon-reload"])
    return f"Removed {path}."
