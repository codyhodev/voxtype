import asyncio
import sys
from pathlib import Path

import pytest
import yaml

from voxtype.cli import build_parser, main
from voxtype.config import Config
from voxtype.dependencies import REQUIRED_DEPENDENCIES, Dependency
from voxtype.dictation import DictationService, DictationState, Utterance
from voxtype.i18n import UiLanguage
from voxtype.paste import PasteShortcut, parse_shortcut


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

    exit_code = main(
        ["init"],
        dependency_checker=checker,
        python_dependency_checker=FakeDependencyChecker(),
        model_store=store,
    )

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

    exit_code = main(
        ["init"],
        dependency_checker=checker,
        python_dependency_checker=FakeDependencyChecker(),
        model_store=store,
    )

    captured = capsys.readouterr()
    report = captured.out + captured.err
    assert exit_code != 0
    assert "pw-record" in report
    assert "PipeWire" in report
    assert "ydotoold" in report
    assert "启动 ydotoold 守护进程" in report
    assert "wl-copy" not in report
    assert store.downloaded == ["iic/SenseVoiceSmall"]


def test_init_reports_missing_python_dependency_and_returns_nonzero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    checker = FakeDependencyChecker()
    store = FakeModelStore()

    class MissingPyTorchChecker:
        def missing_dependencies(self) -> list[Dependency]:
            return [
                Dependency(
                    command="PyTorch",
                    hint="请执行 `uv tool install --force './[cpu]'`。",
                )
            ]

    exit_code = main(
        ["init"],
        dependency_checker=checker,
        python_dependency_checker=MissingPyTorchChecker(),
        model_store=store,
    )

    captured = capsys.readouterr()
    report = captured.out + captured.err
    assert exit_code != 0
    assert "PyTorch" in report
    assert "uv tool install --force './[cpu]'" in report
    assert "系统依赖检查通过" in report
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

    exit_code = main(
        ["init"],
        dependency_checker=checker,
        python_dependency_checker=FakeDependencyChecker(),
        model_store=store,
    )

    assert exit_code == 0
    assert store.downloaded == ["custom/model"]


def test_init_reports_invalid_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("ui_language: ja\n", encoding="utf-8")
    store = FakeModelStore()

    exit_code = main(
        ["init"],
        dependency_checker=FakeDependencyChecker(),
        python_dependency_checker=FakeDependencyChecker(),
        model_store=store,
    )

    captured = capsys.readouterr()
    assert exit_code != 0
    assert "读取配置失败" in captured.err
    assert "ui_language" in captured.err
    assert store.downloaded == []


def test_init_reports_model_download_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    checker = FakeDependencyChecker()
    store = FakeModelStore(error=RuntimeError("network unavailable"))

    exit_code = main(
        ["init"],
        dependency_checker=checker,
        python_dependency_checker=FakeDependencyChecker(),
        model_store=store,
    )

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
        python_dependency_checker=FakeDependencyChecker(),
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
        python_dependency_checker=FakeDependencyChecker(),
        model_store=FakeModelStore(),
    )

    assert exit_code == 0
    assert config_path.read_text(encoding="utf-8") == original


class FakeRecorder:
    def start(self) -> None:
        pass

    def stop(self) -> Utterance:
        raise AssertionError("unused")

    def cancel(self) -> None:
        pass


class FakeDaemonTranscriber:
    def __init__(
        self,
        events: list[str],
        *,
        load_error: Exception | None = None,
        transcribe_error: Exception | None = None,
    ) -> None:
        self.events = events
        self.load_error = load_error
        self.transcribe_error = transcribe_error
        self.load_count = 0

    def load(self) -> None:
        self.events.append("load")
        self.load_count += 1
        if self.load_error is not None:
            raise self.load_error

    def transcribe(self, audio_path: Path) -> str:
        if self.transcribe_error is not None:
            raise self.transcribe_error
        return ""


class FakeClipboard:
    def __init__(self) -> None:
        self.writes: list[str] = []

    def write(self, text: str) -> None:
        self.writes.append(text)

    def wait_until_ready(self, text: str) -> None:
        pass


class FakePaster:
    def __init__(self) -> None:
        self.shortcuts: list[PasteShortcut] = []

    def paste(self, shortcut: PasteShortcut) -> None:
        self.shortcuts.append(shortcut)


class FakeNotifier:
    def __init__(self, error: Exception | None = None) -> None:
        self.messages: list[str] = []
        self.error = error

    def notify(self, message: str) -> None:
        self.messages.append(message)
        if self.error is not None:
            raise self.error


def test_daemon_loads_config_and_model_then_runs_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text(
        "\n".join(
            [
                "paste_shortcut: ctrl+v",
                "device: cuda:0",
                "model: custom/model",
                "language: zh",
                "audio_target: usb-mic",
                "notifications: false",
                "ui_language: en",
                "",
            ]
        ),
        encoding="utf-8",
    )
    events: list[str] = []
    recorder_configs: list[Config] = []
    transcriber_configs: list[Config] = []
    captured_services: list[DictationService] = []
    notifier = FakeNotifier()

    def recorder_factory(config: Config) -> FakeRecorder:
        events.append("recorder")
        recorder_configs.append(config)
        return FakeRecorder()

    def transcriber_factory(config: Config) -> FakeDaemonTranscriber:
        events.append("transcriber")
        transcriber_configs.append(config)
        return FakeDaemonTranscriber(events)

    def daemon_runner(service: DictationService) -> int:
        events.append("run")
        captured_services.append(service)
        return 0

    exit_code = main(
        ["daemon"],
        recorder_factory=recorder_factory,
        transcriber_factory=transcriber_factory,
        clipboard=FakeClipboard(),
        notifier=notifier,
        daemon_runner=daemon_runner,
    )

    assert exit_code == 0
    expected_config = Config(
        paste_shortcut="ctrl+v",
        device="cuda:0",
        model="custom/model",
        language="zh",
        audio_target="usb-mic",
        notifications=False,
        ui_language="en",
    )
    assert recorder_configs == [expected_config]
    assert transcriber_configs == [expected_config]
    assert events == ["transcriber", "load", "recorder", "run"]
    assert len(captured_services) == 1
    assert captured_services[0].state is DictationState.IDLE
    assert notifier.messages == []


def test_daemon_returns_nonzero_when_model_load_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("model: iic/SenseVoiceSmall\n", encoding="utf-8")
    events: list[str] = []
    runner_called = False
    notifier = FakeNotifier()

    def recorder_factory(config: Config) -> FakeRecorder:
        return FakeRecorder()

    def transcriber_factory(config: Config) -> FakeDaemonTranscriber:
        return FakeDaemonTranscriber(events, load_error=RuntimeError("model missing"))

    def daemon_runner(service: DictationService) -> int:
        nonlocal runner_called
        runner_called = True
        return 0

    exit_code = main(
        ["daemon"],
        recorder_factory=recorder_factory,
        transcriber_factory=transcriber_factory,
        clipboard=FakeClipboard(),
        notifier=notifier,
        daemon_runner=daemon_runner,
    )

    captured = capsys.readouterr()
    assert exit_code != 0
    assert runner_called is False
    assert "模型加载失败" in captured.err
    assert "model missing" in captured.err
    assert notifier.messages == ["模型加载失败：iic/SenseVoiceSmall（model missing）"]


def test_daemon_suppresses_model_load_notification_when_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("notifications: false\n", encoding="utf-8")
    events: list[str] = []
    runner_called = False
    notifier = FakeNotifier()

    def transcriber_factory(config: Config) -> FakeDaemonTranscriber:
        return FakeDaemonTranscriber(events, load_error=RuntimeError("model missing"))

    def daemon_runner(service: DictationService) -> int:
        nonlocal runner_called
        runner_called = True
        return 0

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: FakeRecorder(),
        transcriber_factory=transcriber_factory,
        clipboard=FakeClipboard(),
        notifier=notifier,
        daemon_runner=daemon_runner,
    )

    captured = capsys.readouterr()
    assert exit_code != 0
    assert runner_called is False
    assert "模型加载失败" in captured.err
    assert notifier.messages == []


def test_daemon_model_load_failure_survives_notification_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("model: iic/SenseVoiceSmall\n", encoding="utf-8")
    events: list[str] = []
    notifier = FakeNotifier(error=RuntimeError("desktop notification service unavailable"))

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: FakeRecorder(),
        transcriber_factory=lambda config: FakeDaemonTranscriber(
            events, load_error=RuntimeError("model missing")
        ),
        clipboard=FakeClipboard(),
        notifier=notifier,
        daemon_runner=lambda service: 0,
    )

    captured = capsys.readouterr()
    assert exit_code != 0
    assert "模型加载失败" in captured.err
    assert notifier.messages == ["模型加载失败：iic/SenseVoiceSmall（model missing）"]


@pytest.mark.parametrize("notifications", [True, False])
def test_daemon_wires_notifications_config_into_session_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    notifications: bool,
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text(f"notifications: {notifications}\n", encoding="utf-8")
    utterance_path = tmp_path / "utterance.wav"
    utterance_path.write_bytes(b"RIFF")
    captured_services: list[DictationService] = []
    notifier = FakeNotifier()

    class DaemonRecorder(FakeRecorder):
        def stop(self) -> Utterance:
            return Utterance(audio_path=utterance_path, duration_seconds=1.0, is_silent=False)

    def daemon_runner(service: DictationService) -> int:
        captured_services.append(service)
        return 0

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: DaemonRecorder(),
        transcriber_factory=lambda config: FakeDaemonTranscriber(
            [], transcribe_error=RuntimeError("decode failed")
        ),
        clipboard=FakeClipboard(),
        paster=FakePaster(),
        notifier=notifier,
        daemon_runner=daemon_runner,
    )

    assert exit_code == 0
    assert len(captured_services) == 1
    service = captured_services[0]

    async def run_session() -> None:
        await service.toggle()
        await service.toggle()
        await service.wait_until_idle()

    asyncio.run(run_session())

    expected = ["转写失败：decode failed"] if notifications else []
    assert notifier.messages == expected


def test_daemon_restart_invokes_injected_process_restart_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("ui_language: en\n", encoding="utf-8")
    events: list[str] = []

    async def fake_run_daemon(
        service: DictationService,
        *,
        bus_address: str | None = None,
        stop_event: asyncio.Event | None = None,
        ui_language: UiLanguage = "zh",
    ) -> bool:
        events.append(f"run:{ui_language}")
        return True

    monkeypatch.setattr("voxtype.cli.run_daemon", fake_run_daemon)

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: FakeRecorder(),
        transcriber_factory=lambda config: FakeDaemonTranscriber(events),
        clipboard=FakeClipboard(),
        notifier=FakeNotifier(),
        process_restarter=lambda: events.append("restart"),
    )

    assert exit_code == 0
    assert events == ["load", "run:en", "restart"]


def test_daemon_restart_default_adapter_reexecs_current_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("model: iic/SenseVoiceSmall\n", encoding="utf-8")

    async def fake_run_daemon(
        service: DictationService,
        *,
        bus_address: str | None = None,
        stop_event: asyncio.Event | None = None,
        ui_language: UiLanguage = "zh",
    ) -> bool:
        return True

    exec_calls: list[tuple[str, list[str]]] = []

    def fake_execv(path: str, args: list[str]) -> None:
        exec_calls.append((path, args))

    monkeypatch.setattr("voxtype.cli.run_daemon", fake_run_daemon)
    monkeypatch.setattr("voxtype.cli.os.execv", fake_execv)

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: FakeRecorder(),
        transcriber_factory=lambda config: FakeDaemonTranscriber([]),
        clipboard=FakeClipboard(),
        notifier=FakeNotifier(),
    )

    assert exit_code == 0
    assert exec_calls == [(sys.executable, [sys.executable, "-m", "voxtype", "daemon"])]


def test_daemon_quit_does_not_invoke_process_restart_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("model: iic/SenseVoiceSmall\n", encoding="utf-8")

    async def fake_run_daemon(
        service: DictationService,
        *,
        bus_address: str | None = None,
        stop_event: asyncio.Event | None = None,
        ui_language: UiLanguage = "zh",
    ) -> bool:
        return False

    restart_calls: list[str] = []
    monkeypatch.setattr("voxtype.cli.run_daemon", fake_run_daemon)

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: FakeRecorder(),
        transcriber_factory=lambda config: FakeDaemonTranscriber([]),
        clipboard=FakeClipboard(),
        notifier=FakeNotifier(),
        process_restarter=lambda: restart_calls.append("restart"),
    )

    assert exit_code == 0
    assert restart_calls == []


def test_toggle_invokes_dbus_toggle_client() -> None:
    calls: list[str] = []

    def toggle_client() -> None:
        calls.append("toggle")

    exit_code = main(["toggle"], toggle_client=toggle_client)

    assert exit_code == 0
    assert calls == ["toggle"]


def test_toggle_reports_dbus_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def failing_toggle_client() -> None:
        raise RuntimeError("daemon 未运行")

    exit_code = main(["toggle"], toggle_client=failing_toggle_client)

    captured = capsys.readouterr()
    assert exit_code != 0
    assert "daemon 未运行" in captured.err


def test_daemon_uses_configured_paste_shortcut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("paste_shortcut: ctrl+v\n", encoding="utf-8")
    utterance_path = tmp_path / "utterance.wav"
    utterance_path.write_bytes(b"RIFF")
    captured_services: list[DictationService] = []
    paster = FakePaster()

    class DaemonRecorder(FakeRecorder):
        def stop(self) -> Utterance:
            return Utterance(audio_path=utterance_path, duration_seconds=1.0, is_silent=False)

    class DaemonTranscriber(FakeDaemonTranscriber):
        def transcribe(self, audio_path: Path) -> str:
            return "你好"

    def daemon_runner(service: DictationService) -> int:
        captured_services.append(service)
        return 0

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: DaemonRecorder(),
        transcriber_factory=lambda config: DaemonTranscriber([]),
        clipboard=FakeClipboard(),
        paster=paster,
        daemon_runner=daemon_runner,
    )

    assert exit_code == 0
    assert len(captured_services) == 1
    service = captured_services[0]

    async def run_session() -> None:
        await service.toggle()
        await service.toggle()
        await service.wait_until_idle()

    asyncio.run(run_session())

    assert paster.shortcuts == [parse_shortcut("ctrl+v")]


def test_daemon_rejects_invalid_paste_shortcut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("paste_shortcut: ctrl+unknown\n", encoding="utf-8")
    runner_called = False

    def daemon_runner(service: DictationService) -> int:
        nonlocal runner_called
        runner_called = True
        return 0

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: FakeRecorder(),
        transcriber_factory=lambda config: FakeDaemonTranscriber([]),
        clipboard=FakeClipboard(),
        paster=FakePaster(),
        daemon_runner=daemon_runner,
    )

    assert exit_code != 0
    assert runner_called is False
    assert "粘贴快捷键配置无效" in capsys.readouterr().err


def test_daemon_rejects_non_string_paste_shortcut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    config_path = config_home / "voxtype" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("paste_shortcut: null\n", encoding="utf-8")
    runner_called = False

    def daemon_runner(service: DictationService) -> int:
        nonlocal runner_called
        runner_called = True
        return 0

    exit_code = main(
        ["daemon"],
        recorder_factory=lambda config: FakeRecorder(),
        transcriber_factory=lambda config: FakeDaemonTranscriber([]),
        clipboard=FakeClipboard(),
        paster=FakePaster(),
        daemon_runner=daemon_runner,
    )

    assert exit_code != 0
    assert runner_called is False
    assert "粘贴快捷键配置无效" in capsys.readouterr().err
