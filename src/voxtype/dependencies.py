import importlib.util
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Dependency:
    command: str
    hint: str


REQUIRED_DEPENDENCIES: tuple[Dependency, ...] = (
    Dependency(
        command="pw-record",
        hint="请安装 PipeWire 工具（如 pipewire 或 pipewire-bin）。",
    ),
    Dependency(
        command="wl-copy",
        hint="请安装 wl-clipboard。",
    ),
    Dependency(
        command="ydotool",
        hint="请安装 ydotool，并确保当前用户可访问 /dev/uinput。",
    ),
    Dependency(
        command="ydotoold",
        hint="请安装 ydotool 并启动 ydotoold 守护进程。",
    ),
)


class DependencyChecker(Protocol):
    def missing_dependencies(self) -> list[Dependency]: ...


class SystemDependencyChecker:
    def __init__(self, dependencies: Iterable[Dependency] = REQUIRED_DEPENDENCIES) -> None:
        self._dependencies = tuple(dependencies)

    def missing_dependencies(self) -> list[Dependency]:
        return [
            dependency
            for dependency in self._dependencies
            if shutil.which(dependency.command) is None
        ]


class PyTorchDependencyChecker:
    def missing_dependencies(self) -> list[Dependency]:
        if _torch_is_available():
            return []
        return [
            Dependency(
                command="PyTorch",
                hint=(
                    "FunASR 推理需要 PyTorch。CPU 请执行 `uv sync --extra cpu` 或 "
                    "`uv tool install --force './[cpu]'`；CUDA 12.6 请执行 "
                    "`uv sync --extra cuda` 或 `uv tool install --force './[cuda]'`。"
                ),
            )
        ]


def _torch_is_available() -> bool:
    try:
        return importlib.util.find_spec("torch") is not None
    except (ImportError, ValueError):
        return False
