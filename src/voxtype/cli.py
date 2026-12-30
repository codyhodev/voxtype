import argparse
import sys
from collections.abc import Callable, Sequence
from typing import cast

from voxtype.config import write_default_config_if_missing


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="voxtype", description="Linux Wayland 本地语音输入助手")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="生成默认配置（不覆盖已有配置）")
    init_parser.set_defaults(handler=_handle_init)

    daemon_parser = subparsers.add_parser("daemon", help="启动后台守护进程（尚未实现）")
    daemon_parser.set_defaults(handler=_handle_unimplemented)

    toggle_parser = subparsers.add_parser("toggle", help="触发开始或停止听写（尚未实现）")
    toggle_parser.set_defaults(handler=_handle_unimplemented)

    return parser


def _handle_init(_args: argparse.Namespace) -> int:
    config_path, created = write_default_config_if_missing()
    if created:
        print(f"已生成默认配置：{config_path}")
    else:
        print(f"配置文件已存在，未覆盖：{config_path}")
    return 0


def _handle_unimplemented(args: argparse.Namespace) -> int:
    print(f"{args.command} 子命令尚未实现", file=sys.stderr)
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = cast(Callable[[argparse.Namespace], int], args.handler)
    return handler(args)
