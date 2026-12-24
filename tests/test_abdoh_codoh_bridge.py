"""End-to-end localhost IPC bridge tests between Abdoh and standalone Codoh."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from abdoh.claude.brain import system_prompt
from abdoh.codoh_bridge import CodohBridge
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.ipc_server import AbdohIpcServer
from abdoh.router import Router
from abdoh_core.audio.stt import Transcriber
from abdoh_core.events import Bus
from abdoh_core.ipc import LocalBridgeClient, LocalBridgeServer
from codoh.config import CodohConfig
from codoh.engine.voice import Result
from codoh.ipc_server import CodohIpcServer
from codoh.voice_service import CodohVoiceService


class FakeCodohManager:
    """Minimal CodohManager double for IPC bridge end-to-end tests."""

    def __init__(self) -> None:
        self.running_chats = 1
        self.waiting_chats = 1
        self.brief_text = 'Chat: "Fix login" in repo, waiting for approval.'
        self.actions: list[tuple[str, bool]] = []
        self.reports: list[str] = []

    def activity(self) -> tuple[int, int]:
        return self.running_chats, self.waiting_chats

    def brief_for_abdoh(self) -> str:
        return self.brief_text


class FakeAbdohDaemon:
    """Minimal Abdoh Daemon double exposing cfg, paused, mic_leased, and say_later."""

    def __init__(self, app_dir: Path) -> None:
        self.cfg = Config(app_dir=app_dir)
        self.paused = False
        self.busy_talking = False
        self._mic_leased = False
        self.spoken: list[str] = []
        self.lease_events: list[bool] = []
        self.holds: list[bool] = []  # the music held for Codoh's notice, then given back

    @property
    def mic_leased(self) -> bool:
        return self._mic_leased

    def set_mic_lease(self, busy: bool) -> None:
        self._mic_leased = bool(busy)
        self.lease_events.append(self._mic_leased)

    def say_later(self, text: str, still=None, sound=None) -> None:
        self.spoken.append(text)

    def talking(self) -> bool:
        return self.busy_talking

    def hold_others(self, on: bool) -> None:
        self.holds.append(bool(on))


class FakeBrain:
    def __init__(self, turns: list[list[str]]) -> None:
        self.turns = list(turns)
        self.prompts: list[str] = []

    def stream(self, prompt: str, image_png=None):
        self.prompts.append(prompt)
        chunks = self.turns.pop(0) if self.turns else ["Done."]
        yield from chunks


class FakeMic:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False
        self._chunks = [b"\x01\x02" * 4000, b"\x03\x04" * 4000]

    def start(self) -> None:
        self.started = True

    def read(self, timeout: float = 0.5) -> bytes:
        if self._chunks:
            return self._chunks.pop(0)
        time.sleep(0.02)
        return b""

    def stop(self) -> None:
        self.stopped = True


class FakeTranscriber:
    def transcribe(self, audio: bytes) -> str:
        return "add unit tests for the bridge"


class FakeLocalSpeaker:
    def __init__(self) -> None:
        self.said: list[str] = []
        self.event = threading.Event()

    def say(self, text: str) -> None:
        self.said.append(text)
        self.event.set()

    def stop(self) -> None:
        pass


def test_abdoh_router_actions_and_report_over_real_codoh_ipc(tmp_path):
    ipc_dir = tmp_path / "ipc"
    codoh_cfg = CodohConfig(app_dir=tmp_path / "codoh")
    mgr = FakeCodohManager()
    codoh_bus = Bus()

    def fake_act(manager, arg: str, by_phone: bool = False) -> Result:
        manager.actions.append((arg, by_phone))
        return Result(said="", chat="c1", show=True)

    def fake_report(manager, request: str) -> str:
        manager.reports.append(request)
        return f'Here is what Codoh is doing for "{request}": running pytest in c1.'

    with CodohIpcServer(
        codoh_cfg,
        mgr,
        bus=codoh_bus,
        directory=ipc_dir,
        act_fn=fake_act,
        report_fn=fake_report,
    ) as codoh_ipc:
        assert codoh_ipc.running is True
        assert codoh_ipc.port > 0

        bridge = CodohBridge(directory=ipc_dir)
        assert bridge.connected() is True
        st = bridge.status()
        assert st["running"] is True
        assert st["connected"] is True
        assert st["running_chats"] == 1
        assert st["waiting_chats"] == 1
        assert "Fix login" in bridge.brief()

        # 1. Abdoh Router ACTION codoh: send | run tests -> Codoh /ipc/act -> focuses window
        abdoh_cfg = Config(app_dir=tmp_path / "abdoh")
        brain = FakeBrain([["ACTION codoh: send | run tests\n", "Told Codoh to run tests."]])
        router = Router(abdoh_cfg, CommandRegistry(tmp_path / "none.yaml"), brain=brain)
        router.codoh_bridge = bridge
        router.codoh_note = bridge.brief

        reply = " ".join(router.handle("tell Codoh to run tests"))
        assert reply == "Told Codoh to run tests."
        assert mgr.actions == [("send | run tests", False)]
        events = codoh_bus.pending_events()
        assert ("show", None) in events
        assert ("codoh_open", "c1") in events
        # Active chat brief was injected into the prompt
        assert "Fix login" in brain.prompts[0]

        # 2. Abdoh Router ACTION codoh_state: status -> Codoh /ipc/report -> brain follow-up
        brain2 = FakeBrain([["ACTION codoh_state: status\n"], ["Codoh is running pytest."]])
        router.brain = brain2
        reply2 = " ".join(router.handle("what is Codoh doing?"))
        assert reply2 == "Codoh is running pytest."
        assert mgr.reports == ["what is Codoh doing?"]
        assert "running pytest in c1" in brain2.prompts[1]

        # 3. open_app focuses running Codoh via /ipc/open
        codoh_bus.pending_events()  # drain
        assert bridge.open_app("c2") is True
        events2 = codoh_bus.pending_events()
        assert ("show", None) in events2
        assert ("codoh_open", "c2") in events2


def test_codoh_says_its_own_notices_and_abdoh_repeats_none(tmp_path):
    """One voice per Codoh event: Codoh's. Abdoh refuses Codoh's notices (story 301)."""
    ipc_dir = tmp_path / "ipc"
    daemon = FakeAbdohDaemon(tmp_path / "abdoh")
    codoh_cfg = CodohConfig(app_dir=tmp_path / "codoh", abdoh_bridge=True, voice_notify=True)
    local_speaker = FakeLocalSpeaker()

    with AbdohIpcServer(daemon, directory=ipc_dir) as abdoh_ipc:
        assert abdoh_ipc.running is True
        client = LocalBridgeClient("abdoh", directory=ipc_dir)
        voice = CodohVoiceService(
            codoh_cfg, ipc_client=client, speaker_factory=lambda _c: local_speaker
        )
        try:
            assert voice.speak_notice("Codoh is done: all tests pass.") is True
            assert voice.wait_idle(5.0)
            assert local_speaker.said == ["Codoh is done: all tests pass."]
            assert daemon.spoken == []

            # An older Codoh that still hands its notice over is refused (it speaks itself)
            answer = client.post("/ipc/speak", {"text": "Codoh needs you.", "source": "codoh"})
            assert answer["ok"] is False and daemon.spoken == []
            # Abdoh says whether it is talking, so Codoh can wait
            daemon.busy_talking = True
            assert client.get("/ipc/ping")["talking"] is True
            # and whether you talk with it: then your words aren't for Codoh
            assert client.get("/ipc/ping")["with_you"] is False
            daemon.with_you = lambda: True
            assert client.get("/ipc/ping")["with_you"] is True
        finally:
            voice.close()


def test_abdoh_holds_the_music_while_codoh_says_a_notice(tmp_path):
    """Abdoh paused the music for Codoh's notices when it said them; now that Codoh says them,
    it asks Abdoh to do the same around each one (the owner, 2026-12-21)."""
    ipc_dir = tmp_path / "ipc"
    daemon = FakeAbdohDaemon(tmp_path / "abdoh")
    codoh_cfg = CodohConfig(app_dir=tmp_path / "codoh", abdoh_bridge=True, voice_notify=True)
    held_then = []
    local_speaker = FakeLocalSpeaker()
    say = local_speaker.say
    local_speaker.say = lambda text: (held_then.append(list(daemon.holds)), say(text))

    with AbdohIpcServer(daemon, directory=ipc_dir):
        client = LocalBridgeClient("abdoh", directory=ipc_dir)
        voice = CodohVoiceService(
            codoh_cfg, ipc_client=client, speaker_factory=lambda _c: local_speaker
        )
        try:
            assert voice.speak_notice("Codoh wants to run a command. Allow it?") is True
            assert voice.wait_idle(5.0)
            assert held_then == [[True]]  # held while it spoke
            assert daemon.holds == [True, False]  # and given back after
        finally:
            voice.close()


def test_a_hold_codoh_never_ends_runs_out(tmp_path):
    ipc_dir = tmp_path / "ipc"
    daemon = FakeAbdohDaemon(tmp_path / "abdoh")
    with AbdohIpcServer(daemon, directory=ipc_dir) as server:
        server.hold_ttl = 0.1
        client = LocalBridgeClient("abdoh", directory=ipc_dir)
        assert client.post("/ipc/hold", {"busy": True, "owner": "codoh"})["ok"] is True
        deadline = time.monotonic() + 2.0
        while daemon.holds != [True, False] and time.monotonic() < deadline:
            time.sleep(0.02)
        assert daemon.holds == [True, False]  # the music doesn't stay paused for ever


def test_codoh_dictation_acquires_and_releases_abdoh_mic_lease(tmp_path):
    ipc_dir = tmp_path / "ipc"
    daemon = FakeAbdohDaemon(tmp_path / "abdoh")
    daemon.paused = False  # manual pause is False
    codoh_cfg = CodohConfig(app_dir=tmp_path / "codoh", abdoh_bridge=True)

    with AbdohIpcServer(daemon, directory=ipc_dir):
        client = LocalBridgeClient("abdoh", directory=ipc_dir)
        voice = CodohVoiceService(
            codoh_cfg,
            ipc_client=client,
            mic_factory=lambda _c: FakeMic(),
            transcriber_factory=lambda _c: FakeTranscriber(),
        )
        try:
            assert client.get("/ipc/ping")["listening"] is True

            started = voice.dictate_start()
            assert started["ok"] is True
            assert daemon.mic_leased is True
            assert daemon.paused is False  # manual pause untouched!
            assert client.get("/ipc/ping")["listening"] is False

            time.sleep(0.05)
            stopped = voice.dictate_stop()
            assert stopped["ok"] is True
            assert stopped["text"] == "add unit tests for the bridge"
            assert daemon.mic_leased is False
            assert daemon.paused is False
            assert client.get("/ipc/ping")["listening"] is True
        finally:
            voice.close()


def test_abdoh_mic_lease_ttl_auto_expires_if_codoh_crashes(tmp_path):
    ipc_dir = tmp_path / "ipc"
    daemon = FakeAbdohDaemon(tmp_path / "abdoh")

    with AbdohIpcServer(daemon, directory=ipc_dir, lease_ttl=0.12):
        client = LocalBridgeClient("abdoh", directory=ipc_dir)
        res = client.post("/ipc/mic", {"busy": True, "owner": "codoh"})
        assert res["ok"] is True and res["busy"] is True
        assert daemon.mic_leased is True

        # Wait past TTL without releasing; timer auto-expires lease and resumes Abdoh
        deadline = time.monotonic() + 2.0
        while daemon.mic_leased and time.monotonic() < deadline:
            time.sleep(0.02)
        assert daemon.mic_leased is False
        assert client.get("/ipc/ping")["listening"] is True


def test_both_apps_degrade_cleanly_when_sibling_is_offline(tmp_path):
    ipc_dir = tmp_path / "empty-ipc"
    ipc_dir.mkdir()

    # 1. Abdoh's CodohBridge when Codoh is offline and not installed
    bridge_none = CodohBridge(directory=ipc_dir, command_finder=lambda: None)
    assert bridge_none.connected() is False
    assert bridge_none.installed() is False
    assert bridge_none.brief() == ""
    assert "isn't running" in bridge_none.report("status")
    act_res = bridge_none.act("send | hi")
    assert act_res["ok"] is False and "isn't running" in act_res["said"]
    assert bridge_none.open_app() is False

    # 2. Abdoh's CodohBridge launches detached when installed but offline
    launched: list[list[str]] = []

    def fake_popen(cmd, **kwargs):
        launched.append(list(cmd))

    bridge_inst = CodohBridge(
        directory=ipc_dir,
        command_finder=lambda: ["C:/Program Files/Codoh/Codoh.exe", "run", "--show"],
        popen=fake_popen,
    )
    assert bridge_inst.installed() is True
    assert bridge_inst.open_app() is True
    assert launched == [["C:/Program Files/Codoh/Codoh.exe", "run", "--show"]]

    # 3. System prompt omits CODOH block when codoh=False and includes it when codoh=True
    cfg = Config(app_dir=tmp_path / "abdoh")
    assert "ACTION codoh:" not in system_prompt(cfg, codoh=False)
    prompt_on = system_prompt(cfg, codoh=True)
    assert "ACTION codoh:" in prompt_on
    assert "separate coding app connected to Abdoh" in prompt_on

    # 4. CodohVoiceService falls back to local speaker when Abdoh IPC is offline
    codoh_cfg = CodohConfig(app_dir=tmp_path / "codoh", abdoh_bridge=True, voice_notify=True)
    local_speaker = FakeLocalSpeaker()
    voice = CodohVoiceService(
        codoh_cfg,
        ipc_client=LocalBridgeClient("abdoh", directory=ipc_dir),
        speaker_factory=lambda _c: local_speaker,
    )
    try:
        assert voice.speak_notice("Codoh finished locally.") is True
        assert local_speaker.event.wait(timeout=3.0)
        assert local_speaker.said == ["Codoh finished locally."]
    finally:
        voice.close()


# ----- one speech model for both apps (codoh/abdohs_ears.py) -----


class Ears(Transcriber):
    """A speech model that loads in no time and says whose it is and how long the sound was."""

    name = "Parakeet"

    def __init__(self, owner: str, languages=("en",), model: str = "parakeet-v3", gpu=False):
        super().__init__()
        self.owner, self.languages, self.gpu = owner, list(languages), gpu
        self.model_dir = Path("models") / model
        self.loads = 0

    def kind(self) -> dict:
        return {**super().kind(), "gpu": self.gpu}

    def _load(self):
        self.loads += 1
        return object()

    def _recognize(self, model, samples) -> str:
        return f"{self.owner} heard {len(samples) / 16000:.0f} s"


SECOND = b"\1\0" * 16000


class Both:
    """Abdoh's side of the link with its speech model, and Codoh's voice service."""

    def __init__(self, tmp_path, abdohs: Ears | None, codohs, **cfg):
        self.daemon = FakeAbdohDaemon(tmp_path / "abdoh")
        self.daemon.transcriber = abdohs
        if abdohs is not None:
            abdohs.warm_up()
        self.server = AbdohIpcServer(self.daemon, directory=tmp_path / "ipc")
        self.server.start()
        self.voice = CodohVoiceService(
            CodohConfig(app_dir=tmp_path / "codoh", **cfg),
            ipc_client=LocalBridgeClient("abdoh", directory=tmp_path / "ipc"),
            mic_factory=lambda _c: FakeMic(),
            transcriber_factory=codohs if callable(codohs) else lambda _c: codohs,
        )

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.voice.close()
        self.server.stop()


def test_codoh_hears_with_the_speech_model_abdoh_has_loaded(tmp_path):
    codohs = Ears("Codoh", gpu=True)
    with Both(tmp_path, Ears("Abdoh", gpu=True), codohs) as both:
        assert both.voice.transcribe_audio(SECOND) == {"ok": True, "text": "Abdoh heard 1 s"}
        assert both.voice.dictate_start()["ok"]
        time.sleep(0.05)
        assert both.voice.dictate_stop()["text"].startswith("Abdoh heard")
        five_minutes = both.voice.transcribe_audio(SECOND * 300)  # far more than other messages
        assert five_minutes["text"] == "Abdoh heard 300 s"
    assert codohs.loads == 0  # no second copy in memory


def test_codoh_has_its_own_model_when_abdohs_is_another_one(tmp_path):
    others = [
        Ears("Abdoh", languages=["en", "de"]),
        Ears("Abdoh", model="canary"),
        Ears("Abdoh", gpu=False),  # slower than Codoh's own, on the graphics card
        None,
    ]
    for n, abdohs in enumerate(others):
        with Both(tmp_path / str(n), abdohs, Ears("Codoh", gpu=True)) as both:
            assert both.voice.transcribe_audio(SECOND)["text"] == "Codoh heard 1 s"
    with Both(tmp_path / "off", Ears("Abdoh"), Ears("Codoh"), abdoh_bridge=False) as both:
        assert both.voice.transcribe_audio(SECOND)["text"] == "Codoh heard 1 s"  # no link: none


def test_abdohs_model_still_loading_isnt_waited_for(tmp_path):
    with Both(tmp_path, Ears("Abdoh"), Ears("Codoh")) as both:
        both.daemon.transcriber = Ears("Abdoh")  # chosen now, and not loaded yet
        assert both.voice.transcribe_audio(SECOND)["text"] == "Codoh heard 1 s"


def test_an_abdoh_without_this_leaves_codoh_its_own_model(tmp_path):
    with Both(tmp_path, None, Ears("Codoh")) as both:
        both.server.stop()
        with LocalBridgeServer("abdoh", "0.24.1", {}, directory=tmp_path / "ipc"):
            assert both.voice.transcribe_audio(SECOND)["text"] == "Codoh heard 1 s"


def test_abdoh_closing_while_you_talk_loses_nothing(tmp_path):
    with Both(tmp_path, Ears("Abdoh"), Ears("Codoh")) as both:
        ears = both.voice._ensure_transcriber(warm=True)
        assert ears.transcribe(SECOND) == "Abdoh heard 1 s"
        both.server.stop()
        assert ears.transcribe(SECOND * 2) == "Codoh heard 2 s"


def test_codohs_own_model_goes_when_abdohs_is_there_or_nobody_uses_it(tmp_path):
    import gc
    import weakref

    made = []

    def make(_cfg):
        model = Ears("Codoh")
        made.append(weakref.ref(model))
        return model

    with Both(tmp_path, None, make) as both:
        assert both.voice.transcribe_audio(SECOND)["text"] == "Codoh heard 1 s"
        both.daemon.transcriber = Ears("Abdoh")  # Abdoh started, and has it loaded
        both.daemon.transcriber.warm_up()
        assert both.voice.transcribe_audio(SECOND)["text"] == "Abdoh heard 1 s"
        gc.collect()
        assert made[0]() is None  # Codoh's copy is gone at once

        both.server.stop()
        both.voice._let_go_timer.cancel()
        both.voice._let_go_timer, both.voice.keep_model = None, 0.2
        assert both.voice.dictate_start()["ok"]
        time.sleep(0.4)  # longer than it's kept, but you're dictating
        assert both.voice.dictate_stop()["text"].startswith("Codoh heard")
        deadline = time.monotonic() + 5.0
        while both.voice._transcriber is not None and time.monotonic() < deadline:
            time.sleep(0.02)
        gc.collect()
        assert [model() for model in made] == [None] * len(made)  # nobody holds on to it
        assert both.voice.transcribe_audio(SECOND)["text"] == "Codoh heard 1 s"  # and it's back
