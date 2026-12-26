"""Other apps go quieter (or pause) for the whole conversation: the browser, Spotify, a film.

Abdoh uses it for a conversation, Codoh for a notice it says while Abdoh isn't running.
From the moment Abdoh starts listening (or speaking) until the conversation is over, playing
media can stay as is, drop to a share of its volume in the Windows volume mixer, or pause and
resume afterwards. Live calls (Teams, Zoom, Discord, WhatsApp, or any app actively using the
microphone) are never paused and have their own option: stay as is, or drop in volume.
"""

import logging
import os
import threading

from abdoh_core import media_keys, winaudio

log = logging.getLogger(__name__)

FOLLOW_SECONDS = 1.0  # how often the mixer is checked while the others are down

# Known voice/video call programs (lowercase, without .exe): live calls are never paused.
CALL_PROGRAMS = frozenset(
    {
        "teams",
        "ms-teams",
        "msteams",
        "zoom",
        "zoommeetings",
        "discord",
        "whatsapp",
        "skype",
        "slack",
        "telegram",
        "webex",
        "cisco-webex",
        "signal",
        "viber",
        "phoneexperiencehost",
        "facetime",
    }
)


def is_call_session(session, capture_pids: set[int] | None = None, own_pid: int = 0) -> bool:
    """Whether `session` belongs to a live voice/video call rather than pausable media."""
    if session.pid == own_pid:
        return False
    prog = str(getattr(session, "program", "") or "").lower().removesuffix(".exe")
    if prog in CALL_PROGRAMS:
        return True
    if capture_pids and session.pid in capture_pids:
        return True
    return False


def _default_toggle_media() -> None:
    media_keys.press(media_keys.PLAY_PAUSE)


class Ducker:
    """`sessions()` lists the mixer (winaudio.app_sessions), `set_volume(id, percent)` changes
    one app (winaudio.set_session_volume). Safe to call from any thread. With `follow`, a
    background thread lowers apps that start playing while the others are down.

    `leave`: programs that are never touched (the other of the two apps). `look_first`: before the
    music is resumed, see whether you started it again yourself (Play/Pause would stop it)."""

    supports_actions = True

    def __init__(
        self,
        sessions=None,
        set_volume=None,
        own_pid: int | None = None,
        follow_seconds: float | None = FOLLOW_SECONDS,
        capture_pids=None,
        toggle_media=None,
        sounding=None,
        leave: frozenset[str] = frozenset(),
        look_first: bool = False,
    ):
        self._mixer = sessions or winaudio.app_sessions
        self._leave = leave
        self._look_first = look_first
        self._paused_ids: set[str] = set()
        self._set = set_volume or (lambda sid, percent: winaudio.set_session_volume(sid, percent))
        self._capture_pids = capture_pids or winaudio.active_capture_pids
        self._toggle_media = toggle_media or _default_toggle_media
        self._sounding = sounding or winaudio.sounding_ids
        self._own = os.getpid() if own_pid is None else own_pid
        self._follow_seconds = follow_seconds
        self._lock = threading.Lock()
        self._lowered: list[tuple[str, int, int]] | None = None  # (id, before, after)
        self._percent = 100.0
        self._media_action = "duck"
        self._call_action = "duck"
        self._paused_media = False
        self._released = threading.Event()

    def _sessions(self) -> list:
        if not self._leave:
            return self._mixer()
        return [
            s
            for s in self._mixer()
            if str(s.program or "").lower().removesuffix(".exe") not in self._leave
        ]

    def _playing_again(self) -> bool:
        """What was paused makes sound: you pressed play meanwhile."""
        try:
            return bool(self._paused_ids & set(self._sounding()))
        except Exception:
            log.debug("Couldn't tell which apps make sound", exc_info=True)
            return False

    @property
    def ducked(self) -> bool:
        return self._lowered is not None

    @property
    def paused_media(self) -> bool:
        return self._paused_media

    def keep_paused(self) -> bool:
        """You asked for Play/Pause while the media is paused for the conversation: it stays
        paused after it (True), and nothing is to be pressed. False when nothing was paused."""
        with self._lock:
            paused, self._paused_media = self._paused_media, False
        if paused:
            log.info("Media paused for the conversation stays paused")
        return paused

    def _safe_capture_pids(self) -> set[int]:
        try:
            return {int(p) for p in (self._capture_pids() or ()) if p != self._own}
        except Exception:
            log.debug("Couldn't read active capture sessions", exc_info=True)
            return set()

    def duck(
        self,
        percent: float,
        *,
        media_action: str = "duck",
        call_action: str = "duck",
    ) -> int:
        """Handle other playing apps for the conversation until release().

        `media_action`: "nothing" | "duck" | "pause" for music/video players.
        `call_action`: "nothing" | "duck" for live calls (never paused).
        Returns how many sessions were lowered (or 1 if media was paused); does nothing if
        already active.
        """
        with self._lock:
            if self._lowered is not None:
                return 0
            self._lowered = []
            self._percent = percent
            self._media_action = media_action
            self._call_action = call_action
            self._paused_media = False
            sessions = self._sessions()
            need_caps = self._media_action != self._call_action and any(
                s.playing and s.pid != self._own and not s.muted and s.volume > 0 for s in sessions
            )
            caps = self._safe_capture_pids() if need_caps else set()
            lowered, paused = self._apply(sessions, caps)
            # Only the apps that make sound (a dozen silent, nameless ones were listed each time)
            playing = [s for s in sessions if s.pid != self._own and s.playing and s.program]
            if paused:
                log.info(
                    "Paused playing media for the conversation%s",
                    "".join(f"; {s.program}: {_state(s)}" for s in playing),
                )
            if lowered or not paused:
                log.info(
                    "Lowered %d app(s) for the conversation%s",
                    lowered,
                    "".join(f"; {s.program}: {_state(s)}" for s in playing),
                )
            if self._follow_seconds and (media_action == "duck" or call_action == "duck"):
                self._released = threading.Event()
                threading.Thread(
                    target=self._follow, args=(self._released,), name="abdoh-duck", daemon=True
                ).start()
            return lowered + (1 if paused else 0)

    def refresh(self) -> int:
        """While active: lower any app that started playing since. Returns how many were lowered."""
        with self._lock:
            if self._lowered is None:
                return 0
            sessions = self._sessions()
            need_caps = self._media_action != self._call_action and any(
                s.playing and s.pid != self._own and not s.muted and s.volume > 0 for s in sessions
            )
            lowered = self._lower(sessions, self._safe_capture_pids() if need_caps else set())
            if lowered:
                log.info("Lowered %d more app(s) that started playing", lowered)
            return lowered

    def _apply(self, sessions, caps: set[int]) -> tuple[int, bool]:
        lowered = self._lower(sessions, caps)
        paused = False
        if self._media_action == "pause":
            media = [
                s
                for s in sessions
                if s.playing
                and s.pid != self._own
                and not s.muted
                and s.volume > 0
                and not is_call_session(s, caps, self._own)
            ]
            if media:
                # Play/Pause on a player that's paused would start it: only one that's heard
                try:
                    loud = self._sounding()
                    media = [s for s in media if s.id in loud]
                except Exception:
                    log.debug("Couldn't tell which apps make sound", exc_info=True)
                if not media:
                    log.info("Nothing is playing out loud: no Play/Pause press")
            if media:
                try:
                    self._toggle_media()
                    self._paused_media = True
                    self._paused_ids = {s.id for s in media}
                    paused = True
                except Exception:
                    log.debug("Couldn't pause playing media", exc_info=True)
        return lowered, paused

    def _lower(self, sessions, caps: set[int] | None = None) -> int:
        done = {session_id for session_id, _, _ in self._lowered}
        count = 0
        for session in sessions:
            if session.id in done or not session.playing or session.pid == self._own:
                continue
            if session.muted or session.volume <= 0:
                continue
            call = is_call_session(session, caps, self._own)
            action = self._call_action if call else self._media_action
            if action != "duck":
                continue
            after = max(1, round(session.volume * self._percent / 100))
            if after >= session.volume:
                continue
            try:
                if self._set(session.id, after):
                    self._lowered.append((session.id, session.volume, after))
                    count += 1
            except Exception:
                log.debug("Couldn't lower %s", session.program, exc_info=True)
        return count

    def _follow(self, released: threading.Event) -> None:
        while not released.wait(self._follow_seconds):
            try:
                self.refresh()
            except Exception:
                log.debug("Couldn't check the volume mixer", exc_info=True)

    def release(self, resume_media: bool = True) -> None:
        """Give each lowered app its volume back (unless changed meanwhile) and resume media
        we paused (unless the user asked Abdoh to pause/control media during the turn)."""
        with self._lock:
            self._released.set()
            lowered, self._lowered = self._lowered, None
            paused, self._paused_media = self._paused_media, False
            if lowered:
                now = {session.id: session.volume for session in self._sessions()}
                for session_id, before, after in lowered:
                    if session_id in now and abs(now[session_id] - after) <= 1:
                        try:
                            self._set(session_id, before)
                        except Exception:
                            log.debug("Couldn't restore an app's volume", exc_info=True)
                log.info("Gave %d app(s) their volume back", len(lowered))
            if paused and resume_media and self._look_first and self._playing_again():
                log.info("The media you started again plays on")
            elif paused and resume_media:
                try:
                    self._toggle_media()
                    log.info("Resumed media paused for the conversation")
                except Exception:
                    log.debug("Couldn't resume media", exc_info=True)


def abdohs_ducker(**parts) -> Ducker:
    """Abdoh's: it leaves Codoh alone. Codoh asks for quiet while it talks (hold_others), and it
    uses the microphone, so it was taken for a call and its own voice went down to 25%."""
    return Ducker(leave=frozenset({"codoh"}), **parts)


def _state(session) -> str:
    if session.muted:
        return "muted"
    return f"{session.volume}%" + ("" if session.playing else " (not playing)")
