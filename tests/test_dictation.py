import asyncio
import threading
from pathlib import Path

from voxtype.dictation import DictationService, DictationState, Utterance
from voxtype.paste import PasteShortcut, parse_shortcut


def _state(service: DictationService) -> DictationState:
    return service.state


class FakeRecorder:
    def __init__(
        self,
        utterance: Utterance | None = None,
        *,
        start_error: Exception | None = None,
        stop_error: Exception | None = None,
        stop_release: threading.Event | None = None,
    ) -> None:
        self.utterance = utterance
        self.start_error = start_error
        self.stop_error = stop_error
        self.start_count = 0
        self.stop_count = 0
        self.cancel_count = 0
        self.stop_started = threading.Event()
        self.stop_release = stop_release or threading.Event()
        self.stop_release.set()

    def start(self) -> None:
        self.start_count += 1
        if self.start_error is not None:
            raise self.start_error

    def stop(self) -> Utterance:
        self.stop_count += 1
        self.stop_started.set()
        self.stop_release.wait(timeout=5)
        if self.stop_error is not None:
            raise self.stop_error
        assert self.utterance is not None
        return self.utterance

    def cancel(self) -> None:
        self.cancel_count += 1


class FakeTranscriber:
    def __init__(self, text: str | Exception = "你好") -> None:
        self.text = text
        self.paths: list[Path] = []
        self.started = threading.Event()
        self.release = threading.Event()
        self.release.set()
        self.load_count = 0

    def load(self) -> None:
        self.load_count += 1

    def transcribe(self, audio_path: Path) -> str:
        self.paths.append(audio_path)
        self.started.set()
        self.release.wait(timeout=5)
        if isinstance(self.text, Exception):
            raise self.text
        return self.text


class FakeClipboard:
    def __init__(
        self,
        error: Exception | None = None,
        *,
        ready_error: Exception | None = None,
        events: list[str] | None = None,
    ) -> None:
        self.writes: list[str] = []
        self.error = error
        self.ready_error = ready_error
        self.events = events
        self.ready_calls = 0
        self.ready_texts: list[str] = []

    def write(self, text: str) -> None:
        if self.error is not None:
            raise self.error
        self.writes.append(text)
        if self.events is not None:
            self.events.append("clipboard_write")

    def wait_until_ready(self, text: str) -> None:
        self.ready_calls += 1
        self.ready_texts.append(text)
        if self.ready_error is not None:
            raise self.ready_error
        if self.events is not None:
            self.events.append("clipboard_ready")


class FakePaster:
    def __init__(
        self,
        error: Exception | None = None,
        *,
        events: list[str] | None = None,
    ) -> None:
        self.shortcuts: list[PasteShortcut] = []
        self.error = error
        self.events = events
        self.started = threading.Event()
        self.release = threading.Event()
        self.release.set()

    def paste(self, shortcut: PasteShortcut) -> None:
        self.shortcuts.append(shortcut)
        self.started.set()
        if self.events is not None:
            self.events.append("paste")
        self.release.wait(timeout=5)
        if self.error is not None:
            raise self.error


class FakeNotifier:
    def __init__(self, error: Exception | None = None) -> None:
        self.messages: list[str] = []
        self.error = error

    def notify(self, message: str) -> None:
        self.messages.append(message)
        if self.error is not None:
            raise self.error


class BlockingNotifier(FakeNotifier):
    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def notify(self, message: str) -> None:
        self.messages.append(message)
        self.started.set()
        self.release.wait(timeout=5)


def _utterance(
    tmp_path: Path, *, duration: float = 1.0, silent: bool = False, name: str = "utterance.wav"
) -> Utterance:
    path = tmp_path / name
    path.write_bytes(b"RIFF")
    return Utterance(audio_path=path, duration_seconds=duration, is_silent=silent)


def test_toggle_starts_recording_then_stops_transcribes_and_writes_clipboard(
    tmp_path: Path,
) -> None:
    utterance = _utterance(tmp_path)
    recorder = FakeRecorder(utterance)
    transcriber = FakeTranscriber("你好")
    events: list[str] = []
    clipboard = FakeClipboard(events=events)
    paster = FakePaster(
        events=events,
    )
    service = DictationService(recorder, transcriber, clipboard, paster)

    async def scenario() -> None:
        await service.toggle()
        assert service.state == DictationState.RECORDING
        assert recorder.start_count == 1
        assert recorder.stop_count == 0

        await service.toggle()
        assert _state(service) is DictationState.TRANSCRIBING
        await service.wait_until_idle()

    asyncio.run(scenario())

    assert _state(service) is DictationState.IDLE
    assert recorder.start_count == 1
    assert recorder.stop_count == 1
    assert transcriber.paths == [utterance.audio_path]
    assert clipboard.writes == ["你好"]
    assert clipboard.ready_calls == 1
    assert paster.shortcuts == [parse_shortcut("ctrl+shift+v")]
    assert events == ["clipboard_write", "clipboard_ready", "paste"]
    assert not utterance.audio_path.exists()


def test_toggle_while_transcribing_is_ignored(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    recorder = FakeRecorder(utterance)
    transcriber = FakeTranscriber("你好")
    transcriber.release.clear()
    clipboard = FakeClipboard()
    paster = FakePaster()
    service = DictationService(recorder, transcriber, clipboard, paster)

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(transcriber.started.wait, 5)
        assert _state(service) is DictationState.TRANSCRIBING

        await service.toggle()
        assert _state(service) is DictationState.TRANSCRIBING
        assert recorder.start_count == 1

        transcriber.release.set()
        await service.wait_until_idle()

    asyncio.run(scenario())

    assert _state(service) is DictationState.IDLE
    assert recorder.start_count == 1
    assert clipboard.writes == ["你好"]
    assert paster.shortcuts == [parse_shortcut("ctrl+shift+v")]


def test_empty_transcript_does_not_modify_clipboard_and_cleans_up(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    transcriber = FakeTranscriber("   ")
    clipboard = FakeClipboard()
    paster = FakePaster()
    notifier = FakeNotifier()
    service = DictationService(
        FakeRecorder(utterance),
        transcriber,
        clipboard,
        paster,
        notifier=notifier,
    )

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await service.wait_until_idle()

    asyncio.run(scenario())

    assert clipboard.writes == []
    assert clipboard.ready_calls == 0
    assert paster.shortcuts == []
    assert notifier.messages == []
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


async def _run_full_session(service: DictationService) -> None:
    await service.toggle()
    await service.toggle()
    await service.wait_until_idle()


def test_short_or_silent_utterance_skips_transcription_and_clipboard(tmp_path: Path) -> None:
    for duration, silent in ((0.1, False), (1.0, True)):
        path = tmp_path / f"utterance-{duration}-{silent}.wav"
        path.write_bytes(b"RIFF")
        utterance = Utterance(audio_path=path, duration_seconds=duration, is_silent=silent)
        transcriber = FakeTranscriber("不应出现")
        clipboard = FakeClipboard()
        paster = FakePaster()
        notifier = FakeNotifier()
        service = DictationService(
            FakeRecorder(utterance),
            transcriber,
            clipboard,
            paster,
            notifier=notifier,
        )

        asyncio.run(_run_full_session(service))

        assert transcriber.paths == []
        assert clipboard.writes == []
        assert paster.shortcuts == []
        assert notifier.messages == []
        assert _state(service) is DictationState.IDLE
        assert not path.exists()


def test_session_failure_returns_to_idle_and_cleans_up(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    transcriber = FakeTranscriber(RuntimeError("model failed"))
    clipboard = FakeClipboard()
    paster = FakePaster()
    notifier = FakeNotifier()
    service = DictationService(
        FakeRecorder(utterance),
        transcriber,
        clipboard,
        paster,
        notifier=notifier,
    )

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await service.wait_until_idle()

    asyncio.run(scenario())

    assert clipboard.writes == []
    assert paster.shortcuts == []
    assert notifier.messages == ["转写失败：model failed"]
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_recorder_stop_failure_returns_to_idle_and_notifies(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    recorder = FakeRecorder(utterance, stop_error=RuntimeError("pw-record failed"))
    notifier = FakeNotifier()
    service = DictationService(
        recorder,
        FakeTranscriber(),
        FakeClipboard(),
        FakePaster(),
        notifier=notifier,
    )

    asyncio.run(_run_full_session(service))

    assert notifier.messages == ["录音失败：pw-record failed"]
    assert _state(service) is DictationState.IDLE


def test_recorder_start_failure_stays_idle_and_notifies(tmp_path: Path) -> None:
    recorder = FakeRecorder(_utterance(tmp_path), start_error=RuntimeError("no microphone"))
    notifier = FakeNotifier()
    service = DictationService(
        recorder,
        FakeTranscriber(),
        FakeClipboard(),
        FakePaster(),
        notifier=notifier,
    )

    async def scenario() -> None:
        await service.toggle()

    asyncio.run(scenario())

    assert _state(service) is DictationState.IDLE
    assert notifier.messages == ["录音失败：no microphone"]


def test_quit_while_recording_cancels_recorder_and_returns_idle(tmp_path: Path) -> None:
    recorder = FakeRecorder(_utterance(tmp_path))
    service = DictationService(recorder, FakeTranscriber(), FakeClipboard(), FakePaster())

    async def scenario() -> None:
        await service.toggle()
        await service.quit()

    asyncio.run(scenario())

    assert recorder.cancel_count == 1
    assert _state(service) is DictationState.IDLE


def test_quit_while_transcribing_discards_transcript_and_cleans_up(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    transcriber = FakeTranscriber("你好")
    transcriber.release.clear()
    clipboard = FakeClipboard()
    paster = FakePaster()
    service = DictationService(FakeRecorder(utterance), transcriber, clipboard, paster)

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(transcriber.started.wait, 5)
        await service.quit()
        transcriber.release.set()
        await asyncio.sleep(0.01)

    asyncio.run(scenario())

    assert clipboard.writes == []
    assert paster.shortcuts == []
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_restart_cancels_active_session_and_discards_utterance(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    transcriber = FakeTranscriber("你好")
    transcriber.release.clear()
    clipboard = FakeClipboard()
    paster = FakePaster()
    service = DictationService(
        FakeRecorder(utterance),
        transcriber,
        clipboard,
        paster,
    )

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(transcriber.started.wait, 5)
        assert _state(service) is DictationState.TRANSCRIBING

        await service.restart()

        assert _state(service) is DictationState.IDLE
        assert not utterance.audio_path.exists()

    try:
        asyncio.run(scenario())
    finally:
        transcriber.release.set()

    assert clipboard.writes == []
    assert paster.shortcuts == []


def test_quit_while_stopping_recording_cleans_up_utterance(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    stop_release = threading.Event()
    recorder = FakeRecorder(utterance, stop_release=stop_release)
    clipboard = FakeClipboard()
    paster = FakePaster()
    service = DictationService(recorder, FakeTranscriber("你好"), clipboard, paster)

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(recorder.stop_started.wait, 5)
        quit_task = asyncio.create_task(service.quit())
        await asyncio.sleep(0.01)
        stop_release.set()
        await quit_task

    asyncio.run(scenario())

    assert clipboard.writes == []
    assert paster.shortcuts == []
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_consecutive_sessions_each_write_clipboard(tmp_path: Path) -> None:
    first = _utterance(tmp_path, name="first.wav")
    second = _utterance(tmp_path, name="second.wav")
    utterances = [first, second]
    recorder = FakeRecorder()
    transcriber = FakeTranscriber("你好")
    clipboard = FakeClipboard()
    paster = FakePaster()
    service = DictationService(recorder, transcriber, clipboard, paster)

    async def scenario() -> None:
        for utterance in utterances:
            recorder.utterance = utterance
            await service.toggle()
            await service.toggle()
            await service.wait_until_idle()

    asyncio.run(scenario())

    assert recorder.start_count == 2
    assert clipboard.writes == ["你好", "你好"]
    assert paster.shortcuts == [parse_shortcut("ctrl+shift+v"), parse_shortcut("ctrl+shift+v")]
    assert not first.audio_path.exists()
    assert not second.audio_path.exists()


def test_paste_failure_returns_to_idle_and_keeps_clipboard(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    clipboard = FakeClipboard()
    paster = FakePaster(RuntimeError("ydotoold 未运行"))
    notifier = FakeNotifier()
    service = DictationService(
        FakeRecorder(utterance),
        FakeTranscriber("你好"),
        clipboard,
        paster,
        notifier=notifier,
    )

    asyncio.run(_run_full_session(service))

    assert clipboard.writes == ["你好"]
    assert paster.shortcuts == [parse_shortcut("ctrl+shift+v")]
    assert notifier.messages == ["粘贴失败：ydotoold 未运行"]
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_clipboard_write_failure_notifies_and_skips_ready_and_paste(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    clipboard = FakeClipboard(error=RuntimeError("wl-copy 失败"))
    paster = FakePaster()
    notifier = FakeNotifier()
    service = DictationService(
        FakeRecorder(utterance),
        FakeTranscriber("你好"),
        clipboard,
        paster,
        notifier=notifier,
    )

    asyncio.run(_run_full_session(service))

    assert clipboard.ready_calls == 0
    assert paster.shortcuts == []
    assert notifier.messages == ["剪贴板写入失败：wl-copy 失败"]
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_clipboard_readiness_failure_skips_paste_and_returns_to_idle(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    clipboard = FakeClipboard(ready_error=RuntimeError("剪贴板未就绪"))
    paster = FakePaster()
    notifier = FakeNotifier()
    service = DictationService(
        FakeRecorder(utterance),
        FakeTranscriber("你好"),
        clipboard,
        paster,
        notifier=notifier,
    )

    asyncio.run(_run_full_session(service))

    assert clipboard.writes == ["你好"]
    assert clipboard.ready_calls == 1
    assert paster.shortcuts == []
    assert notifier.messages == ["剪贴板就绪失败：剪贴板未就绪"]
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_notifications_disabled_suppresses_all_failure_notifications(tmp_path: Path) -> None:
    failure_cases = [
        "start",
        "stop",
        "transcribe",
        "clipboard_write",
        "clipboard_ready",
        "paste",
    ]
    for name in failure_cases:
        utterance = _utterance(tmp_path, name=f"{name}.wav")
        notifier = FakeNotifier()
        recorder = FakeRecorder(
            utterance,
            start_error=RuntimeError("start failed") if name == "start" else None,
            stop_error=RuntimeError("stop failed") if name == "stop" else None,
        )
        transcriber = FakeTranscriber(
            RuntimeError("transcribe failed") if name == "transcribe" else "你好"
        )
        clipboard = FakeClipboard(
            RuntimeError("write failed") if name == "clipboard_write" else None,
            ready_error=RuntimeError("ready failed") if name == "clipboard_ready" else None,
        )
        paster = FakePaster(RuntimeError("paste failed") if name == "paste" else None)
        service = DictationService(
            recorder,
            transcriber,
            clipboard,
            paster,
            notifier=notifier,
            notifications=False,
        )

        if name == "start":
            asyncio.run(service.toggle())
        else:
            asyncio.run(_run_full_session(service))

        assert notifier.messages == [], name
        assert _state(service) is DictationState.IDLE, name


def test_session_returns_idle_before_slow_failure_notification_finishes(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    notifier = BlockingNotifier()
    service = DictationService(
        FakeRecorder(utterance),
        FakeTranscriber(RuntimeError("model failed")),
        FakeClipboard(),
        FakePaster(),
        notifier=notifier,
    )

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(notifier.started.wait, 5)
        assert _state(service) is DictationState.IDLE
        notifier.release.set()
        await service.wait_until_idle()

    try:
        asyncio.run(scenario())
    finally:
        notifier.release.set()

    assert notifier.messages == ["转写失败：model failed"]


def test_new_session_is_not_reset_when_previous_failure_notification_finishes(
    tmp_path: Path,
) -> None:
    utterance = _utterance(tmp_path)
    recorder = FakeRecorder(utterance)
    notifier = BlockingNotifier()
    service = DictationService(
        recorder,
        FakeTranscriber(RuntimeError("model failed")),
        FakeClipboard(),
        FakePaster(),
        notifier=notifier,
    )

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(notifier.started.wait, 5)
        assert _state(service) is DictationState.IDLE

        await service.toggle()
        assert _state(service) is DictationState.RECORDING
        notifier.release.set()
        await service.wait_until_idle()
        assert _state(service) is DictationState.RECORDING
        assert recorder.start_count == 2

        await service.quit()

    try:
        asyncio.run(scenario())
    finally:
        notifier.release.set()

    assert notifier.messages == ["转写失败：model failed"]
    assert recorder.cancel_count == 1
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_start_failure_returns_idle_before_slow_notification_finishes(tmp_path: Path) -> None:
    recorder = FakeRecorder(_utterance(tmp_path), start_error=RuntimeError("no microphone"))
    notifier = BlockingNotifier()
    service = DictationService(
        recorder,
        FakeTranscriber(),
        FakeClipboard(),
        FakePaster(),
        notifier=notifier,
    )

    async def scenario() -> None:
        toggle_task = asyncio.create_task(service.toggle())
        await asyncio.to_thread(notifier.started.wait, 5)
        assert _state(service) is DictationState.IDLE
        notifier.release.set()
        await toggle_task

    try:
        asyncio.run(scenario())
    finally:
        notifier.release.set()

    assert notifier.messages == ["录音失败：no microphone"]


def test_notification_adapter_failure_does_not_crash_session(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    notifier = FakeNotifier(error=RuntimeError("notification bus unavailable"))
    service = DictationService(
        FakeRecorder(utterance),
        FakeTranscriber(RuntimeError("model failed")),
        FakeClipboard(),
        FakePaster(),
        notifier=notifier,
    )

    asyncio.run(_run_full_session(service))

    assert notifier.messages == ["转写失败：model failed"]
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_toggle_while_pasting_is_ignored(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    recorder = FakeRecorder(utterance)
    clipboard = FakeClipboard()
    paster = FakePaster()
    paster.release.clear()
    service = DictationService(recorder, FakeTranscriber("你好"), clipboard, paster)

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(paster.started.wait, 5)
        assert _state(service) is DictationState.PASTING

        await service.toggle()
        assert _state(service) is DictationState.PASTING
        assert recorder.start_count == 1

        paster.release.set()
        await service.wait_until_idle()

    asyncio.run(scenario())

    assert _state(service) is DictationState.IDLE
    assert recorder.start_count == 1
    assert paster.shortcuts == [parse_shortcut("ctrl+shift+v")]


def test_custom_paste_shortcut_is_used(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    paster = FakePaster()
    service = DictationService(
        FakeRecorder(utterance),
        FakeTranscriber("你好"),
        FakeClipboard(),
        paster,
        paste_shortcut=parse_shortcut("ctrl+v"),
    )

    asyncio.run(_run_full_session(service))

    assert paster.shortcuts == [parse_shortcut("ctrl+v")]


def test_quit_while_pasting_returns_idle(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    clipboard = FakeClipboard()
    paster = FakePaster()
    paster.release.clear()
    service = DictationService(
        FakeRecorder(utterance),
        FakeTranscriber("你好"),
        clipboard,
        paster,
    )

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(paster.started.wait, 5)
        quit_task = asyncio.create_task(service.quit())
        await asyncio.sleep(0.02)

        assert not quit_task.done()
        assert _state(service) is DictationState.PASTING

        paster.release.set()
        await quit_task

    asyncio.run(scenario())

    assert clipboard.writes == ["你好"]
    assert paster.shortcuts == [parse_shortcut("ctrl+shift+v")]
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()
