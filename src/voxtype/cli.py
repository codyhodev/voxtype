import argparse
import asyncio
import os
import sys
from collections.abc import Callable, Sequence
from functools import partial
from typing import cast

from voxtype.clipboard import WlClipboard
from voxtype.config import Config, load_config, write_default_config_if_missing
from voxtype.dbus_daemon import run_daemon, send_toggle
from voxtype.dependencies import (
    DependencyChecker,
    PyTorchDependencyChecker,
    SystemDependencyChecker,
)
from voxtype.dictation import Clipboard, DictationService, Recorder, Transcriber
from voxtype.i18n import UiLanguage
from voxtype.models import ModelScopeModelStore, ModelStore
from voxtype.notifications import FreedesktopNotifier, Notifier, notify_safely
from voxtype.paste import Paster, YdotoolPaster, parse_shortcut
from voxtype.recorder import PwRecordRecorder
from voxtype.transcriber import FunASRTranscriber

RecorderFactory = Callable[[Config], Recorder]
TranscriberFactory = Callable[[Config], Transcriber]
ToggleClient = Callable[[], None]
DaemonRunner = Callable[[DictationService], int]
ProcessRestarter = Callable[[], None]


def _default_recorder_factory(config: Config) -> Recorder:
    return PwRecordRecorder(audio_target=config.audio_target)


def _default_transcriber_factory(config: Config) -> Transcriber:
    return FunASRTranscriber(
        model_id=config.model,
        device=config.device,
        language=config.language,
    )


def _default_toggle_client() -> None:
    asyncio.run(send_toggle())


def _default_process_restarter() -> None:
    os.execv(sys.executable, [sys.executable, "-m", "voxtype", "daemon"])


def _default_daemon_runner(
    service: DictationService,
    *,
    ui_language: UiLanguage = "zh",
    process_restarter: ProcessRestarter | None = None,
) -> int:
    restarter = process_restarter or _default_process_restarter
    try:
        restart_requested = asyncio.run(run_daemon(service, ui_language=ui_language))
    except KeyboardInterrupt:
        return 0
    if restart_requested:
        restarter()
    return 0


def build_parser(
    dependency_checker: DependencyChecker | None = None,
    model_store: ModelStore | None = None,
    *,
    python_dependency_checker: DependencyChecker | None = None,
    recorder_factory: RecorderFactory | None = None,
    transcriber_factory: TranscriberFactory | None = None,
    clipboard: Clipboard | None = None,
    paster: Paster | None = None,
    notifier: Notifier | None = None,
    daemon_runner: DaemonRunner | None = None,
    toggle_client: ToggleClient | None = None,
    process_restarter: ProcessRestarter | None = None,
) -> argparse.ArgumentParser:
    checker = dependency_checker or SystemDependencyChecker()
    python_checker = python_dependency_checker or PyTorchDependencyChecker()
    store = model_store or ModelScopeModelStore()
    recorder_factory = recorder_factory or _default_recorder_factory
    transcriber_factory = transcriber_factory or _default_transcriber_factory
    clipboard_writer = clipboard if clipboard is not None else WlClipboard()
    paster = paster if paster is not None else YdotoolPaster()
    notifier = notifier if notifier is not None else FreedesktopNotifier()
    trigger = toggle_client or _default_toggle_client
    parser = argparse.ArgumentParser(prog="voxtype", description="Linux Wayland 本地语音输入助手")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser(
        "init", help="生成默认配置、下载模型并检查系统依赖（不覆盖已有配置）"
    )
    init_parser.set_defaults(
        handler=partial(
            _handle_init,
            dependency_checker=checker,
            python_dependency_checker=python_checker,
            model_store=store,
        )
    )

    daemon_parser = subparsers.add_parser(
        "daemon", help="启动后台守护进程（手动前台运行，加载配置和模型）"
    )
    daemon_parser.set_defaults(
        handler=partial(
            _handle_daemon,
            recorder_factory=recorder_factory,
            transcriber_factory=transcriber_factory,
            clipboard=clipboard_writer,
            paster=paster,
            notifier=notifier,
            daemon_runner=daemon_runner,
            process_restarter=process_restarter,
        )
    )

    toggle_parser = subparsers.add_parser("toggle", help="触发开始或停止听写")
    toggle_parser.set_defaults(handler=partial(_handle_toggle, toggle_client=trigger))

    return parser


def _handle_init(
    _args: argparse.Namespace,
    *,
    dependency_checker: DependencyChecker,
    python_dependency_checker: DependencyChecker,
    model_store: ModelStore,
) -> int:
    config_path, created = write_default_config_if_missing()
    if created:
        print(f"已生成默认配置：{config_path}")
    else:
        print(f"配置文件已存在，未覆盖：{config_path}")

    try:
        config = load_config(config_path)
    except Exception as exc:
        print(f"读取配置失败：{exc}", file=sys.stderr)
        return 1
    model_ready = False
    try:
        model_path = model_store.download(config.model)
    except Exception as exc:
        print(f"模型下载失败：{config.model}（{exc}）", file=sys.stderr)
    else:
        model_ready = True
        print(f"模型已下载：{config.model}（{model_path}）")

    missing = dependency_checker.missing_dependencies()
    if missing:
        print("缺少以下系统依赖：", file=sys.stderr)
        for dependency in missing:
            print(f"- {dependency.command}：{dependency.hint}", file=sys.stderr)
    else:
        print("系统依赖检查通过")

    missing_python = python_dependency_checker.missing_dependencies()
    if missing_python:
        print("缺少以下运行依赖：", file=sys.stderr)
        for dependency in missing_python:
            print(f"- {dependency.command}：{dependency.hint}", file=sys.stderr)
    else:
        print("运行依赖检查通过")
    return 0 if model_ready and not missing and not missing_python else 1


def _handle_daemon(
    _args: argparse.Namespace,
    *,
    recorder_factory: RecorderFactory,
    transcriber_factory: TranscriberFactory,
    clipboard: Clipboard,
    paster: Paster,
    notifier: Notifier,
    daemon_runner: DaemonRunner | None,
    process_restarter: ProcessRestarter | None,
) -> int:
    try:
        config = load_config()
    except Exception as exc:
        print(f"读取配置失败：{exc}", file=sys.stderr)
        return 1

    try:
        paste_shortcut = parse_shortcut(config.paste_shortcut)
    except ValueError as exc:
        print(f"粘贴快捷键配置无效：{exc}", file=sys.stderr)
        return 1

    transcriber = transcriber_factory(config)
    try:
        transcriber.load()
    except Exception as exc:
        message = f"模型加载失败：{config.model}（{exc}）"
        print(message, file=sys.stderr)
        if config.notifications:
            notify_safely(notifier, message)
        return 1

    recorder = recorder_factory(config)
    service = DictationService(
        recorder,
        transcriber,
        clipboard,
        paster,
        paste_shortcut=paste_shortcut,
        notifier=notifier,
        notifications=config.notifications,
    )
    if daemon_runner is not None:
        return daemon_runner(service)
    return _default_daemon_runner(
        service,
        ui_language=config.ui_language,
        process_restarter=process_restarter,
    )


def _handle_toggle(
    _args: argparse.Namespace,
    *,
    toggle_client: ToggleClient,
) -> int:
    try:
        toggle_client()
    except Exception as exc:
        print(f"无法通知 voxtype daemon：{exc}", file=sys.stderr)
        return 1
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    dependency_checker: DependencyChecker | None = None,
    model_store: ModelStore | None = None,
    python_dependency_checker: DependencyChecker | None = None,
    recorder_factory: RecorderFactory | None = None,
    transcriber_factory: TranscriberFactory | None = None,
    clipboard: Clipboard | None = None,
    paster: Paster | None = None,
    notifier: Notifier | None = None,
    daemon_runner: DaemonRunner | None = None,
    toggle_client: ToggleClient | None = None,
    process_restarter: ProcessRestarter | None = None,
) -> int:
    parser = build_parser(
        dependency_checker=dependency_checker,
        model_store=model_store,
        python_dependency_checker=python_dependency_checker,
        recorder_factory=recorder_factory,
        transcriber_factory=transcriber_factory,
        clipboard=clipboard,
        paster=paster,
        notifier=notifier,
        daemon_runner=daemon_runner,
        toggle_client=toggle_client,
        process_restarter=process_restarter,
    )
    args = parser.parse_args(argv)
    handler = cast(Callable[[argparse.Namespace], int], args.handler)
    return handler(args)
