"""The keyboard's media keys (Windows): Play/Pause for the music both apps hold while they talk."""

import sys

PLAY_PAUSE = 0xB3


def press(code: int, presses: int = 1) -> None:
    """Press a key by its Windows virtual-key code. Raises OSError elsewhere."""
    if sys.platform != "win32":
        raise OSError("Media keys only work on Windows for now.")
    import ctypes

    for _ in range(presses):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)  # key up
