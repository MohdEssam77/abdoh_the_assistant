"""Single-instance lock, plus a tiny localhost socket so a second launch can show the window."""

from pathlib import Path

from abdoh_core.instance import InstanceLock as _CoreInstanceLock
from abdoh_core.instance import ask_running_instance_to_show as _core_ask_running

STATE_DIR = Path.home() / ".abdoh"


class InstanceLock(_CoreInstanceLock):
    """Holds an OS file lock on ~/.abdoh/abdoh.lock while Abdoh runs."""

    def __init__(self, state_dir: Path = STATE_DIR):
        super().__init__(state_dir=state_dir, name="abdoh")


def ask_running_instance_to_show(state_dir: Path = STATE_DIR) -> bool:
    """Tell the running Abdoh to show its window. True if it answered."""
    return _core_ask_running(state_dir=state_dir, name="abdoh")
