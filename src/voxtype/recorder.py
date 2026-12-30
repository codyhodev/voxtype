import os
import signal
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path

from voxtype.dictation import Utterance

SILENCE_AMPLITUDE_THRESHOLD = 500


class PwRecordRecorder:
    def __init__(self, *, audio_target: str, temp_dir: Path | None = None) -> None:
        self._audio_target = audio_target
        self._temp_dir = temp_dir
        self._process: subprocess.Popen[str] | None = None
        self._audio_path: Path | None = None

    def start(self) -> None:
        if self._process is not None:
            raise RuntimeError("录音已在进行中")
        fd, raw_path = tempfile.mkstemp(prefix="voxtype-", suffix=".wav", dir=self._temp_dir)
        os.close(fd)
        audio_path = Path(raw_path)
        self._audio_path = audio_path
        try:
            self._process = subprocess.Popen(
                self._build_command(audio_path),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
        except Exception:
            self._audio_path = None
            audio_path.unlink(missing_ok=True)
            raise

    def stop(self) -> Utterance:
        process = self._process
        audio_path = self._audio_path
        if process is None or audio_path is None:
            raise RuntimeError("当前没有进行中的录音")
        self._process = None
        self._audio_path = None
        try:
            stderr = self._stop_process(process)
            if process.returncode not in (0, -signal.SIGINT, -signal.SIGTERM):
                detail = stderr.strip() or f"退出码 {process.returncode}"
                raise RuntimeError(f"pw-record 录音失败：{detail}")
            return self._analyze_audio(audio_path)
        except Exception:
            audio_path.unlink(missing_ok=True)
            raise

    def cancel(self) -> None:
        process = self._process
        audio_path = self._audio_path
        self._process = None
        self._audio_path = None
        if process is not None:
            self._terminate_process(process)
        if audio_path is not None:
            audio_path.unlink(missing_ok=True)

    def _build_command(self, audio_path: Path) -> list[str]:
        command = [
            "pw-record",
            "--rate",
            "16000",
            "--channels",
            "1",
            "--format",
            "s16",
        ]
        if self._audio_target != "auto":
            command.extend(["--target", self._audio_target])
        command.append(str(audio_path))
        return command

    def _stop_process(self, process: subprocess.Popen[str]) -> str:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
        try:
            _, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            _, stderr = process.communicate()
        return stderr or ""

    def _terminate_process(self, process: subprocess.Popen[str]) -> None:
        if process.poll() is None:
            process.terminate()
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()

    def _analyze_audio(self, audio_path: Path) -> Utterance:
        try:
            with wave.open(str(audio_path), "rb") as wav_file:
                sample_rate = wav_file.getframerate()
                sample_width = wav_file.getsampwidth()
                frame_count = wav_file.getnframes()
                frames = wav_file.readframes(frame_count)
        except (OSError, wave.Error, EOFError) as exc:
            raise RuntimeError(f"无法读取录音文件：{exc}") from exc
        duration = frame_count / sample_rate if sample_rate else 0.0
        return Utterance(
            audio_path=audio_path,
            duration_seconds=duration,
            is_silent=_is_silent(frames, sample_width),
        )


def _is_silent(frames: bytes, sample_width: int) -> bool:
    if sample_width != 2:
        return not any(frames)
    if len(frames) % 2:
        frames = frames[:-1]
    samples = array("h")
    samples.frombytes(frames)
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max((abs(sample) for sample in samples), default=0)
    return peak < SILENCE_AMPLITUDE_THRESHOLD
