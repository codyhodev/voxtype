from pathlib import Path

import pytest

from voxtype.dependencies import SystemDependencyChecker


def _make_executable(path: Path) -> None:
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(0o755)


def test_system_dependency_checker_reports_no_missing_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for command in ("pw-record", "wl-copy", "ydotool", "ydotoold"):
        _make_executable(tmp_path / command)
    monkeypatch.setenv("PATH", str(tmp_path))

    assert SystemDependencyChecker().missing_dependencies() == []


def test_system_dependency_checker_reports_only_missing_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for command in ("pw-record", "ydotool"):
        _make_executable(tmp_path / command)
    monkeypatch.setenv("PATH", str(tmp_path))

    missing = SystemDependencyChecker().missing_dependencies()

    assert [dependency.command for dependency in missing] == ["wl-copy", "ydotoold"]
    assert all(dependency.hint for dependency in missing)
