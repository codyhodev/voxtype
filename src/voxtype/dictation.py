import asyncio
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol

from voxtype.config import DEFAULT_PASTE_SHORTCUT
from voxtype.notifications import Notifier, notify_safely
from voxtype.paste import Paster, PasteShortcut, parse_shortcut

logger = logging.getLogger(__name__)

MIN_UTTERANCE_DURATION_SECONDS = 0.3


class DictationState(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"
    PASTING = "pasting"


@dataclass(frozen=True, slots=True)
class Utterance:
    audio_path: Path
    duration_seconds: float
    is_silent: bool


class Recorder(Protocol):
    def start(self) -> None: ...

    def stop(self) -> Utterance: ...

    def cancel(self) -> None: ...


class Transcriber(Protocol):
    def load(self) -> None: ...

    def transcribe(self, audio_path: Path) -> str: ...


class Clipboard(Protocol):
    def write(self, text: str) -> None: ...

    def wait_until_ready(self, text: str) -> None: ...


StateListener = Callable[[DictationState], None]


async def _transcribe_in_daemon_thread(transcriber: Transcriber, audio_path: Path) -> str:
    loop = asyncio.get_running_loop()
    future: asyncio.Future[str] = loop.create_future()

    def complete(result: str | None, error: BaseException | None) -> None:
        if future.done():
            return
        if error is not None:
            future.set_exception(error)
        else:
            future.set_result(result or "")

    def worker() -> None:
        result: str | None = None
        error: BaseException | None = None
        try:
            result = transcriber.transcribe(audio_path)
        except BaseException as exc:
            error = exc
        try:
            loop.call_soon_threadsafe(complete, result, error)
        except RuntimeError:
            pass

    threading.Thread(target=worker, daemon=True, name="voxtype-transcribe").start()
    return await future


class DictationService:
    def __init__(
        self,
        recorder: Recorder,
        transcriber: Transcriber,
        clipboard: Clipboard,
        paster: Paster,
        *,
        paste_shortcut: PasteShortcut | None = None,
        notifier: Notifier | None = None,
        notifications: bool = True,
    ) -> None:
        self._recorder = recorder
        self._transcriber = transcriber
        self._clipboard = clipboard
        self._paster = paster
        self._paste_shortcut = (
            paste_shortcut if paste_shortcut is not None else parse_shortcut(DEFAULT_PASTE_SHORTCUT)
        )
        self._notifier = notifier
        self._notifications = notifications
        self._state = DictationState.IDLE
        self._state_listeners: list[StateListener] = []
        self._session_task: asyncio.Task[None] | None = None
        self._session_generation = 0

    @property
    def state(self) -> DictationState:
        return self._state

    def add_state_listener(self, listener: StateListener) -> Callable[[], None]:
        self._state_listeners.append(listener)

        def remove() -> None:
            try:
                self._state_listeners.remove(listener)
            except ValueError:
                pass

        return remove

    def _set_state(self, state: DictationState) -> None:
        if state is self._state:
            return
        self._state = state
        for listener in list(self._state_listeners):
            try:
                listener(state)
            except Exception:
                logger.exception("听写状态监听器失败")

    async def toggle(self) -> None:
        if self._state is DictationState.IDLE:
            self._session_generation += 1
            self._set_state(DictationState.RECORDING)
            try:
                self._recorder.start()
            except Exception as exc:
                logger.exception("启动录音失败")
                await self._fail_session(f"录音失败：{exc}")
        elif self._state is DictationState.RECORDING:
            self._set_state(DictationState.TRANSCRIBING)
            self._session_task = asyncio.create_task(self._finish_session(self._session_generation))

    async def wait_until_idle(self) -> None:
        task = self._session_task
        if task is not None:
            await task
        self._session_task = None

    async def restart(self) -> None:
        await self.quit()

    async def quit(self) -> None:
        if self._state is DictationState.RECORDING:
            try:
                await asyncio.to_thread(self._recorder.cancel)
            except Exception:
                logger.exception("取消录音失败")
            self._set_state(DictationState.IDLE)
        elif self._state in (DictationState.TRANSCRIBING, DictationState.PASTING):
            task = self._session_task
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            self._set_state(DictationState.IDLE)
            self._session_task = None

    async def _fail_session(self, message: str, utterance: Utterance | None = None) -> None:
        self._set_state(DictationState.IDLE)
        if utterance is not None:
            utterance.audio_path.unlink(missing_ok=True)
        if not self._notifications or self._notifier is None:
            return
        await asyncio.to_thread(notify_safely, self._notifier, message)

    async def _finish_session(self, generation: int) -> None:
        utterance: Utterance | None = None
        stop_future = asyncio.ensure_future(asyncio.to_thread(self._recorder.stop))
        try:
            try:
                utterance = await asyncio.shield(stop_future)
            except asyncio.CancelledError:
                if not stop_future.cancelled():
                    try:
                        utterance = await stop_future
                    except Exception:
                        logger.exception("停止录音失败")
                raise
            except Exception as exc:
                logger.exception("录音失败")
                await self._fail_session(f"录音失败：{exc}")
                return
            if utterance.duration_seconds < MIN_UTTERANCE_DURATION_SECONDS or utterance.is_silent:
                return
            try:
                text = await _transcribe_in_daemon_thread(self._transcriber, utterance.audio_path)
            except Exception as exc:
                logger.exception("转写失败")
                await self._fail_session(f"转写失败：{exc}", utterance)
                return
            transcript = text.strip()
            if not transcript:
                return
            try:
                await asyncio.to_thread(self._clipboard.write, transcript)
            except Exception as exc:
                logger.exception("剪贴板写入失败")
                await self._fail_session(f"剪贴板写入失败：{exc}", utterance)
                return
            try:
                await asyncio.to_thread(self._clipboard.wait_until_ready, transcript)
            except Exception as exc:
                logger.exception("剪贴板就绪失败")
                await self._fail_session(f"剪贴板就绪失败：{exc}", utterance)
                return
            self._set_state(DictationState.PASTING)
            paste_future = asyncio.ensure_future(
                asyncio.to_thread(self._paster.paste, self._paste_shortcut)
            )
            try:
                await asyncio.shield(paste_future)
            except asyncio.CancelledError:
                if not paste_future.cancelled():
                    try:
                        await paste_future
                    except Exception:
                        logger.exception("粘贴失败")
                raise
            except Exception as exc:
                logger.exception("粘贴失败")
                await self._fail_session(f"粘贴失败：{exc}", utterance)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("听写会话失败")
        finally:
            if utterance is not None:
                utterance.audio_path.unlink(missing_ok=True)
            if generation == self._session_generation:
                self._set_state(DictationState.IDLE)
