from pathlib import Path

import pytest
import yaml

from voxtype.cli import build_parser, main


def test_cli_exposes_init_daemon_and_toggle_commands() -> None:
    help_text = build_parser().format_help()

    assert "init" in help_text
    assert "daemon" in help_text
    assert "toggle" in help_text


def test_init_creates_default_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))

    exit_code = main(["init"])

    assert exit_code == 0
    config_path = config_home / "voxtype" / "config.yaml"
    assert yaml.safe_load(config_path.read_text(encoding="utf-8")) == {
        "paste_shortcut": "ctrl+shift+v",
        "device": "cpu",
        "model": "iic/SenseVoiceSmall",
        "language": "auto",
        "audio_target": "auto",
        "notifications": True,
        "ui_language": "zh",
    }


def test_init_preserves_existing_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    original = "model: custom/model\nlanguage: zh\n"
    config_path.write_text(original, encoding="utf-8")

    exit_code = main(["init"])

    assert exit_code == 0
    assert config_path.read_text(encoding="utf-8") == original
