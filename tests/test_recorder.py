import sys
import time
from pathlib import Path

import pytest

from voxtype.recorder import PwRecordRecorder


def _install_fake_pw_record(
    tmp_path: Path, *, exit_code: int = 0, interrupt_exit_code: int = 0
) -> Path:
    log_path = tmp_path / "pw-record.log"
    script = tmp_path / "pw-record"
    script.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import os, signal, struct, sys, time, wave",
                "stop = False",
                "def handle(signum, frame):",
                "    global stop",
                "    stop = True",
                "signal.signal(signal.SIGINT, handle)",
                "signal.signal(signal.SIGTERM, handle)",
                "args = sys.argv[1:]",
                "log = os.environ['FAKE_PW_LOG']",
                "with open(log, 'a', encoding='utf-8') as f:",
                "    f.write(' '.join(args) + '\\n')",
                f"if {exit_code} != 0:",
                "    sys.stderr.write('pw-record failed\\n')",
                f"    sys.exit({exit_code})",
                "path = args[-1]",
                f"if {interrupt_exit_code} != 0:",
                "    sys.stderr.write(path + '\\n')",
                "duration = float(os.environ.get('FAKE_PW_DURATION', '1.0'))",
                "amplitude = int(os.environ.get('FAKE_PW_AMPLITUDE', '1000'))",
                "rate = 16000",
                "with wave.open(path, 'wb') as wav:",
                "    wav.setnchannels(1)",
                "    wav.setsampwidth(2)",
                "    wav.setframerate(rate)",
                "    sample = struct.pack('<h', amplitude)",
                "    wav.writeframes(sample * int(rate * duration))",
                "while not stop:",
                "    time.sleep(0.01)",
                f"if {interrupt_exit_code} != 0:",
                f"    sys.exit({interrupt_exit_code})",
                "",
            ]
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)
    return log_path


def _wait_for_log(log_path: Path) -> None:
    for _ in range(200):
        if log_path.exists():
            return
        time.sleep(0.01)
    raise AssertionError("假 pw-record 未启动")


def _configure_fake(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    exit_code: int = 0,
    interrupt_exit_code: int = 0,
) -> Path:
    log_path = _install_fake_pw_record(
        tmp_path, exit_code=exit_code, interrupt_exit_code=interrupt_exit_code
    )
    monkeypatch.setenv("PATH", f"{tmp_path}:{Path('/usr/bin')}:{Path('/bin')}")
    monkeypatch.setenv("FAKE_PW_LOG", str(log_path))
    return log_path


def test_pw_record_records_16khz_mono_s16_wav_to_configured_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = _configure_fake(tmp_path, monkeypatch)
    temp_dir = tmp_path / "audio"
    temp_dir.mkdir()
    recorder = PwRecordRecorder(audio_target="alsa_input.usb-mic", temp_dir=temp_dir)

    recorder.start()
    _wait_for_log(log_path)
    utterance = recorder.stop()

    args = log_path.read_text(encoding="utf-8").strip().split(" ")
    assert args == [
        "--rate",
        "16000",
        "--channels",
        "1",
        "--format",
        "s16",
        "--target",
        "alsa_input.usb-mic",
        str(utterance.audio_path),
    ]
    assert utterance.audio_path.parent == temp_dir
    assert utterance.audio_path.suffix == ".wav"
    assert utterance.duration_seconds == pytest.approx(1.0, abs=0.02)
    assert utterance.is_silent is False
    assert list(temp_dir.iterdir()) == [utterance.audio_path]


def test_pw_record_auto_target_omits_target_argument(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = _configure_fake(tmp_path, monkeypatch)
    temp_dir = tmp_path / "audio"
    temp_dir.mkdir()
    recorder = PwRecordRecorder(audio_target="auto", temp_dir=temp_dir)

    recorder.start()
    _wait_for_log(log_path)
    utterance = recorder.stop()

    args = log_path.read_text(encoding="utf-8").strip().split(" ")
    assert "--target" not in args
    assert args[:6] == ["--rate", "16000", "--channels", "1", "--format", "s16"]
    assert args[-1] == str(utterance.audio_path)


def test_pw_record_detects_silent_utterance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = _configure_fake(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_PW_AMPLITUDE", "0")
    temp_dir = tmp_path / "audio"
    temp_dir.mkdir()
    recorder = PwRecordRecorder(audio_target="auto", temp_dir=temp_dir)

    recorder.start()
    _wait_for_log(log_path)
    utterance = recorder.stop()

    assert utterance.is_silent is True


def test_pw_record_reports_duration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log_path = _configure_fake(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_PW_DURATION", "0.1")
    temp_dir = tmp_path / "audio"
    temp_dir.mkdir()
    recorder = PwRecordRecorder(audio_target="auto", temp_dir=temp_dir)

    recorder.start()
    _wait_for_log(log_path)
    utterance = recorder.stop()

    assert utterance.duration_seconds == pytest.approx(0.1, abs=0.02)


def test_pw_record_stop_accepts_nonzero_exit_after_interrupt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = _configure_fake(tmp_path, monkeypatch, interrupt_exit_code=1)
    temp_dir = tmp_path / "audio"
    temp_dir.mkdir()
    recorder = PwRecordRecorder(audio_target="auto", temp_dir=temp_dir)

    recorder.start()
    _wait_for_log(log_path)
    utterance = recorder.stop()

    assert utterance.duration_seconds == pytest.approx(1.0, abs=0.02)
    assert not utterance.is_silent


def test_pw_record_cancel_stops_process_and_removes_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = _configure_fake(tmp_path, monkeypatch)
    temp_dir = tmp_path / "audio"
    temp_dir.mkdir()
    recorder = PwRecordRecorder(audio_target="auto", temp_dir=temp_dir)

    recorder.start()
    _wait_for_log(log_path)
    recorder.cancel()

    assert list(temp_dir.iterdir()) == []


def test_pw_record_failure_raises_and_removes_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = _configure_fake(tmp_path, monkeypatch, exit_code=1)
    temp_dir = tmp_path / "audio"
    temp_dir.mkdir()
    recorder = PwRecordRecorder(audio_target="auto", temp_dir=temp_dir)

    recorder.start()
    _wait_for_log(log_path)
    with pytest.raises(RuntimeError, match="pw-record failed"):
        recorder.stop()

    assert list(temp_dir.iterdir()) == []
