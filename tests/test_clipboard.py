import sys
from pathlib import Path

import pytest

from voxtype.clipboard import WlClipboard


def _install_fake_wl_copy(tmp_path: Path, *, exit_code: int = 0) -> Path:
    output = tmp_path / "clipboard.txt"
    script = tmp_path / "wl-copy"
    script.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import os, sys",
                "data = sys.stdin.read()",
                f"open({str(output)!r}, 'w', encoding='utf-8').write(data)",
                f"sys.exit({exit_code})",
            ]
        ),
        encoding="utf-8",
    )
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
