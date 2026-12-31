import sys
from pathlib import Path

import pytest

from voxtype.paste import PasteShortcut, YdotoolPaster, build_ydotool_command, parse_shortcut


def test_parse_default_ctrl_shift_v_shortcut() -> None:
    assert parse_shortcut("ctrl+shift+v") == PasteShortcut(("leftctrl", "leftshift", "v"))


def test_parse_ctrl_v_shortcut() -> None:
    assert parse_shortcut("ctrl+v") == PasteShortcut(("leftctrl", "v"))


def test_parse_shortcut_is_case_insensitive_and_trims_whitespace() -> None:
    assert parse_shortcut(" Ctrl + Alt + V ") == PasteShortcut(("leftctrl", "leftalt", "v"))


@pytest.mark.parametrize(
    "shortcut",
    [
        "",
        "v",
        "ctrl+",
        "+v",
        "ctrl+shift",
        "ctrl+unknown",
        "ctrl+alt",
        "ctrl+ctrl+v",
        "ctrl+leftctrl+v",
    ],
)
def test_parse_shortcut_rejects_invalid_values(shortcut: str) -> None:
    with pytest.raises(ValueError):
        parse_shortcut(shortcut)


@pytest.mark.parametrize("shortcut", [None, 123, ["ctrl", "v"]])
def test_parse_shortcut_rejects_non_string_values(shortcut: object) -> None:
    with pytest.raises(ValueError):
        parse_shortcut(shortcut)


def test_build_ydotool_command_for_ctrl_shift_v() -> None:
    assert build_ydotool_command(parse_shortcut("ctrl+shift+v")) == [
        "ydotool",
        "key",
        "29:1",
        "42:1",
        "47:1",
        "47:0",
        "42:0",
        "29:0",
    ]


def test_build_ydotool_command_for_ctrl_v() -> None:
    assert build_ydotool_command(parse_shortcut("ctrl+v")) == [
        "ydotool",
        "key",
        "29:1",
        "47:1",
        "47:0",
        "29:0",
    ]


def _install_fake_ydotool(
    tmp_path: Path, *, exit_code: int = 0, output: Path | None = None
) -> Path:
    script = tmp_path / "ydotool"
    args_file = output or (tmp_path / "ydotool-args.txt")
    script.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import sys",
                f"with open({str(args_file)!r}, 'w', encoding='utf-8') as f:",
                "    f.write('\\n'.join(sys.argv[1:]))",
                f"sys.exit({exit_code})",
            ]
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)
    return args_file


def test_ydotool_paster_runs_ydotool_with_key_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    args_file = _install_fake_ydotool(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))

    YdotoolPaster().paste(parse_shortcut("ctrl+shift+v"))

    assert args_file.read_text(encoding="utf-8").splitlines() == [
        "key",
        "29:1",
        "42:1",
        "47:1",
        "47:0",
        "42:0",
        "29:0",
    ]


def test_ydotool_paster_raises_when_ydotool_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_ydotool(tmp_path, exit_code=1)
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(RuntimeError):
        YdotoolPaster().paste(parse_shortcut("ctrl+v"))


def test_ydotool_paster_raises_when_ydotool_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(RuntimeError):
        YdotoolPaster().paste(parse_shortcut("ctrl+v"))


def test_ydotool_paster_raises_when_ydotool_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "ydotool"
    script.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import time",
                "time.sleep(5)",
            ]
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr("voxtype.paste.YDOTOOL_TIMEOUT_SECONDS", 0.05)

    with pytest.raises(RuntimeError):
        YdotoolPaster().paste(parse_shortcut("ctrl+v"))
