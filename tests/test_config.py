from pathlib import Path

import pytest

from voxtype.config import Config, default_config_path, load_config, write_default_config_if_missing


def test_default_config_path_uses_xdg_config_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert default_config_path() == tmp_path / "voxtype" / "config.yaml"


def test_default_config_path_falls_back_to_home_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert default_config_path() == tmp_path / ".config" / "voxtype" / "config.yaml"


def test_load_config_reads_generated_default_yaml(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    write_default_config_if_missing(config_path)

    config = load_config(config_path)

    assert config == Config(
        paste_shortcut="ctrl+shift+v",
        device="cpu",
        model="iic/SenseVoiceSmall",
        language="auto",
        audio_target="auto",
        notifications=True,
        ui_language="zh",
    )


def test_load_config_reads_custom_values(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "\n".join(
            [
                "paste_shortcut: ctrl+v",
                "device: cuda:0",
                "model: custom/model",
                "language: zh",
                "audio_target: alsa_input.usb-microphone",
                "notifications: false",
                "ui_language: en",
                "",
            ]
        ),
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config == Config(
        paste_shortcut="ctrl+v",
        device="cuda:0",
        model="custom/model",
        language="zh",
        audio_target="alsa_input.usb-microphone",
        notifications=False,
        ui_language="en",
    )


def test_load_config_rejects_unknown_ui_language(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text("ui_language: ja\n", encoding="utf-8")

    with pytest.raises(ValueError, match="ui_language"):
        load_config(config_path)
