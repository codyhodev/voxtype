import asyncio
import threading
from pathlib import Path

from voxtype.dictation import DictationService, DictationState, Utterance


def _state(service: DictationService) -> DictationState:
    return service.state


class FakeRecorder:
    def __init__(
        self,
        utterance: Utterance | None = None,
        *,
        start_error: Exception | None = None,
        stop_release: threading.Event | None = None,
    ) -> None:
        self.utterance = utterance
        self.start_error = start_error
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
    def __init__(self, error: Exception | None = None) -> None:
        self.writes: list[str] = []
        self.error = error

    def write(self, text: str) -> None:
        if self.error is not None:
            raise self.error
        self.writes.append(text)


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
    clipboard = FakeClipboard()
    service = DictationService(recorder, transcriber, clipboard)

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
    assert not utterance.audio_path.exists()


def test_toggle_while_transcribing_is_ignored(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    recorder = FakeRecorder(utterance)
    transcriber = FakeTranscriber("你好")
    transcriber.release.clear()
    clipboard = FakeClipboard()
    service = DictationService(recorder, transcriber, clipboard)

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


def test_empty_transcript_does_not_modify_clipboard_and_cleans_up(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    transcriber = FakeTranscriber("   ")
    clipboard = FakeClipboard()
    service = DictationService(FakeRecorder(utterance), transcriber, clipboard)

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await service.wait_until_idle()

    asyncio.run(scenario())

    assert clipboard.writes == []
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
        service = DictationService(FakeRecorder(utterance), transcriber, clipboard)

        asyncio.run(_run_full_session(service))

        assert transcriber.paths == []
        assert clipboard.writes == []
        assert _state(service) is DictationState.IDLE
        assert not path.exists()


def test_session_failure_returns_to_idle_and_cleans_up(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    transcriber = FakeTranscriber(RuntimeError("model failed"))
    clipboard = FakeClipboard()
    service = DictationService(FakeRecorder(utterance), transcriber, clipboard)

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await service.wait_until_idle()

    asyncio.run(scenario())

    assert clipboard.writes == []
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_recorder_start_failure_stays_idle(tmp_path: Path) -> None:
    recorder = FakeRecorder(_utterance(tmp_path), start_error=RuntimeError("no microphone"))
    service = DictationService(recorder, FakeTranscriber(), FakeClipboard())

    async def scenario() -> None:
        await service.toggle()

    asyncio.run(scenario())

    assert _state(service) is DictationState.IDLE


def test_quit_while_recording_cancels_recorder_and_returns_idle(tmp_path: Path) -> None:
    recorder = FakeRecorder(_utterance(tmp_path))
    service = DictationService(recorder, FakeTranscriber(), FakeClipboard())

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
    service = DictationService(FakeRecorder(utterance), transcriber, clipboard)

    async def scenario() -> None:
        await service.toggle()
        await service.toggle()
        await asyncio.to_thread(transcriber.started.wait, 5)
        await service.quit()
        transcriber.release.set()
        await asyncio.sleep(0.01)

    asyncio.run(scenario())

    assert clipboard.writes == []
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_quit_while_stopping_recording_cleans_up_utterance(tmp_path: Path) -> None:
    utterance = _utterance(tmp_path)
    stop_release = threading.Event()
    recorder = FakeRecorder(utterance, stop_release=stop_release)
    clipboard = FakeClipboard()
    service = DictationService(recorder, FakeTranscriber("你好"), clipboard)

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
    assert _state(service) is DictationState.IDLE
    assert not utterance.audio_path.exists()


def test_consecutive_sessions_each_write_clipboard(tmp_path: Path) -> None:
    first = _utterance(tmp_path, name="first.wav")
    second = _utterance(tmp_path, name="second.wav")
    utterances = [first, second]
    recorder = FakeRecorder()
    transcriber = FakeTranscriber("你好")
    clipboard = FakeClipboard()
    service = DictationService(recorder, transcriber, clipboard)

    async def scenario() -> None:
        for utterance in utterances:
            recorder.utterance = utterance
            await service.toggle()
            await service.toggle()
            await service.wait_until_idle()

    asyncio.run(scenario())

    assert recorder.start_count == 2
    assert clipboard.writes == ["你好", "你好"]
    assert not first.audio_path.exists()
    assert not second.audio_path.exists()
