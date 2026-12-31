import os
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from voxtype.i18n import UiLanguage, parse_ui_language

DEFAULT_PASTE_SHORTCUT = "ctrl+shift+v"


@dataclass(frozen=True, slots=True)
class Config:
    paste_shortcut: str = DEFAULT_PASTE_SHORTCUT
    device: str = "cpu"
    model: str = "iic/SenseVoiceSmall"
    language: str = "auto"
    audio_target: str = "auto"
    notifications: bool = True
    ui_language: UiLanguage = "zh"

    def __post_init__(self) -> None:
        parse_ui_language(self.ui_language)


def default_config_path() -> Path:
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config_home:
        config_root = Path(xdg_config_home)
    else:
        config_root = Path.home() / ".config"
    return config_root / "voxtype" / "config.yaml"


def _resolve_config_path(path: Path | None) -> Path:
    return path if path is not None else default_config_path()


def _render_config(config: Config) -> str:
    return yaml.safe_dump(
        asdict(config),
        sort_keys=False,
        allow_unicode=True,
    )


def load_config(path: Path | None = None) -> Config:
    config_path = _resolve_config_path(path)
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"配置文件必须是 YAML 映射：{config_path}")
    return Config(**data)


def write_default_config_if_missing(path: Path | None = None) -> tuple[Path, bool]:
    config_path = _resolve_config_path(path)
    if config_path.exists():
        return config_path, False

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(_render_config(Config()), encoding="utf-8")
    return config_path, True
