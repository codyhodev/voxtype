from pathlib import Path

import pytest
import yaml

from voxtype.cli import build_parser, main
from voxtype.dependencies import REQUIRED_DEPENDENCIES, Dependency


class FakeDependencyChecker:
    def __init__(self, missing: list[str] | None = None) -> None:
        self._missing = missing or []

    def missing_dependencies(self) -> list[Dependency]:
        dependencies = {dependency.command: dependency for dependency in REQUIRED_DEPENDENCIES}
        return [dependencies[command] for command in self._missing if command in dependencies]


class FakeModelStore:
    def __init__(self, error: Exception | None = None) -> None:
        self.downloaded: list[str] = []
        self._error = error

    def download(self, model_id: str) -> Path:
        self.downloaded.append(model_id)
        if self._error is not None:
            raise self._error
        return Path("/fake/models") / model_id


def test_init_downloads_default_model_when_dependencies_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    checker = FakeDependencyChecker()
    store = FakeModelStore()

    exit_code = main(["init"], dependency_checker=checker, model_store=store)

    assert exit_code == 0
    assert store.downloaded == ["iic/SenseVoiceSmall"]
    assert "iic/SenseVoiceSmall" in capsys.readouterr().out


def test_init_reports_missing_dependencies_and_returns_nonzero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    checker = FakeDependencyChecker(missing=["pw-record", "ydotoold"])
    store = FakeModelStore()

    exit_code = main(["init"], dependency_checker=checker, model_store=store)

    captured = capsys.readouterr()
    report = captured.out + captured.err
    assert exit_code != 0
    assert "pw-record" in report
    assert "PipeWire" in report
    assert "ydotoold" in report
    assert "启动 ydotoold 守护进程" in report
    assert "wl-copy" not in report
    assert store.downloaded == ["iic/SenseVoiceSmall"]


def test_init_downloads_model_from_existing_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("model: custom/model\n", encoding="utf-8")
    checker = FakeDependencyChecker()
    store = FakeModelStore()

    exit_code = main(["init"], dependency_checker=checker, model_store=store)

    assert exit_code == 0
    assert store.downloaded == ["custom/model"]


def test_init_reports_model_download_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    checker = FakeDependencyChecker()
    store = FakeModelStore(error=RuntimeError("network unavailable"))

    exit_code = main(["init"], dependency_checker=checker, model_store=store)

    captured = capsys.readouterr()
    assert exit_code != 0
    assert "模型下载失败" in captured.err
    assert "network unavailable" in captured.err


def test_cli_exposes_init_daemon_and_toggle_commands() -> None:
    help_text = build_parser().format_help()

    assert "init" in help_text
    assert "daemon" in help_text
    assert "toggle" in help_text


def test_init_creates_default_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))

    exit_code = main(
        ["init"],
        dependency_checker=FakeDependencyChecker(),
        model_store=FakeModelStore(),
    )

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

    exit_code = main(
        ["init"],
        dependency_checker=FakeDependencyChecker(),
        model_store=FakeModelStore(),
    )

    assert exit_code == 0
    assert config_path.read_text(encoding="utf-8") == original
