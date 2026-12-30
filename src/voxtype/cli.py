import argparse
import sys
from collections.abc import Callable, Sequence
from functools import partial
from typing import cast

from voxtype.config import load_config, write_default_config_if_missing
from voxtype.dependencies import DependencyChecker, SystemDependencyChecker
from voxtype.models import ModelScopeModelStore, ModelStore


def build_parser(
    dependency_checker: DependencyChecker | None = None,
    model_store: ModelStore | None = None,
) -> argparse.ArgumentParser:
    checker = dependency_checker or SystemDependencyChecker()
    store = model_store or ModelScopeModelStore()
    parser = argparse.ArgumentParser(prog="voxtype", description="Linux Wayland 本地语音输入助手")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser(
        "init", help="生成默认配置、下载模型并检查系统依赖（不覆盖已有配置）"
    )
    init_parser.set_defaults(
        handler=partial(_handle_init, dependency_checker=checker, model_store=store)
    )

    daemon_parser = subparsers.add_parser("daemon", help="启动后台守护进程（尚未实现）")
    daemon_parser.set_defaults(handler=_handle_unimplemented)

    toggle_parser = subparsers.add_parser("toggle", help="触发开始或停止听写（尚未实现）")
    toggle_parser.set_defaults(handler=_handle_unimplemented)

    return parser


def _handle_init(
    _args: argparse.Namespace,
    *,
    dependency_checker: DependencyChecker,
    model_store: ModelStore,
) -> int:
    config_path, created = write_default_config_if_missing()
    if created:
        print(f"已生成默认配置：{config_path}")
    else:
        print(f"配置文件已存在，未覆盖：{config_path}")

    config = load_config(config_path)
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
    return 0 if model_ready and not missing else 1


def _handle_unimplemented(args: argparse.Namespace) -> int:
    print(f"{args.command} 子命令尚未实现", file=sys.stderr)
    return 1


def main(
    argv: Sequence[str] | None = None,
    *,
    dependency_checker: DependencyChecker | None = None,
    model_store: ModelStore | None = None,
) -> int:
    parser = build_parser(dependency_checker=dependency_checker, model_store=model_store)
    args = parser.parse_args(argv)
    handler = cast(Callable[[argparse.Namespace], int], args.handler)
    return handler(args)
