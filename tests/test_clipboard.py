import subprocess
import sys
import time
from pathlib import Path

import pytest

from voxtype.clipboard import WlClipboard


def _install_fake_wl_copy(
    tmp_path: Path,
    *,
    exit_code: int = 0,
    hold_open_seconds: float = 0.0,
    defer_write_seconds: float = 0.0,
) -> Path:
    output = tmp_path / "clipboard.txt"
    script = tmp_path / "wl-copy"
    lines = [
        f"#!{sys.executable}",
        "import os, sys, time",
        "args = sys.argv[1:]",
        "data = '' if '--clear' in args else sys.stdin.read()",
    ]
    if defer_write_seconds > 0:
        lines.extend(
            [
                "if '--clear' not in args:",
                "    pid = os.fork()",
                "    if pid == 0:",
                f"        time.sleep({defer_write_seconds!r})",
                f"        with open({str(output)!r}, 'w', encoding='utf-8') as f:",
                "            f.write(data)",
                "        os._exit(0)",
                f"    sys.exit({exit_code})",
            ]
        )
    lines.extend(
        [
            f"with open({str(output)!r}, 'w', encoding='utf-8') as f:",
            "    f.write(data)",
        ]
    )
    if hold_open_seconds > 0:
        lines.extend(
            [
                "pid = os.fork()",
                "if pid == 0:",
                f"    time.sleep({hold_open_seconds!r})",
                "    os._exit(0)",
            ]
        )
    lines.append(f"sys.exit({exit_code})")
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(0o755)
    return output


def test_wl_clipboard_writes_text_to_wl_copy_stdin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = _install_fake_wl_copy(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))

    WlClipboard().write("你好，世界\n第二行")

    assert output.read_text(encoding="utf-8") == "你好，世界\n第二行"


def test_wl_clipboard_raises_when_wl_copy_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_wl_copy(tmp_path, exit_code=1)
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(RuntimeError):
        WlClipboard().write("你好")


def test_wl_clipboard_does_not_wait_for_wl_copy_background_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_wl_copy(tmp_path, hold_open_seconds=5)
    monkeypatch.setenv("PATH", str(tmp_path))

    started = time.monotonic()
    WlClipboard().write("你好")

    assert time.monotonic() - started < 2


def _install_fake_wl_paste(tmp_path: Path, *, responses: list[tuple[int, str]]) -> None:
    counter = tmp_path / "wl-paste-count.txt"
    script = tmp_path / "wl-paste"
    script.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import sys",
                "from pathlib import Path",
                f"counter = Path({str(counter)!r})",
                "count = int(counter.read_text()) if counter.exists() else 0",
                "counter.write_text(str(count + 1))",
                f"responses = {responses!r}",
                "code, output = responses[min(count, len(responses) - 1)]",
                "sys.stdout.write(output)",
                "raise SystemExit(code)",
            ]
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)


def test_wl_clipboard_clears_old_selection_before_writing_new_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = _install_fake_wl_copy(tmp_path, defer_write_seconds=1)
    output.write_text("你好", encoding="utf-8")
    script = tmp_path / "wl-paste"
    script.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import sys",
                "from pathlib import Path",
                f"path = Path({str(output)!r})",
                "data = path.read_text(encoding='utf-8') if path.exists() else ''",
                "if not data:",
                "    sys.exit(1)",
                "sys.stdout.write(data)",
            ]
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))

    clipboard = WlClipboard(ready_timeout=0.05, poll_interval=0.01)
    clipboard.write("你好")

    with pytest.raises(RuntimeError):
        clipboard.wait_until_ready("你好")


def test_wl_clipboard_waits_until_new_text_is_in_clipboard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_wl_paste(tmp_path, responses=[(1, ""), (0, "旧内容"), (0, "你好")])
    monkeypatch.setenv("PATH", str(tmp_path))

    WlClipboard(ready_timeout=2.0, poll_interval=0.01).wait_until_ready("你好")

    assert int((tmp_path / "wl-paste-count.txt").read_text()) == 3


def test_wl_clipboard_raises_when_selection_is_not_ready_in_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_wl_paste(tmp_path, responses=[(1, "")])
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(RuntimeError):
        WlClipboard(ready_timeout=0.05, poll_interval=0.01).wait_until_ready("你好")


def test_wl_clipboard_raises_when_wl_paste_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(RuntimeError):
        WlClipboard(ready_timeout=0.05, poll_interval=0.01).wait_until_ready("你好")


def test_wl_clipboard_poll_timeout_does_not_exceed_ready_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timeouts: list[float] = []

    def fake_run(*args: object, **kwargs: object) -> None:
        timeout = kwargs["timeout"]
        assert isinstance(timeout, float)
        timeouts.append(timeout)
        raise subprocess.TimeoutExpired(cmd=["wl-paste"], timeout=timeout)

    monkeypatch.setattr("voxtype.clipboard.subprocess.run", fake_run)

    with pytest.raises(RuntimeError):
        WlClipboard(ready_timeout=0.01, poll_interval=0.001).wait_until_ready("你好")

    assert timeouts
    assert all(timeout <= 0.01 for timeout in timeouts)
