from typing import Literal

UiLanguage = Literal["zh", "en"]

UI_LANGUAGE_MENU_LABELS: dict[UiLanguage, tuple[str, str]] = {
    "zh": ("退出", "重启"),
    "en": ("Quit", "Restart"),
}


def parse_ui_language(value: object) -> UiLanguage:
    if not isinstance(value, str) or value not in UI_LANGUAGE_MENU_LABELS:
        supported = "、".join(UI_LANGUAGE_MENU_LABELS)
        raise ValueError(f"ui_language 必须是 {supported} 之一：{value}")
    return value


def menu_labels(ui_language: str) -> tuple[str, str]:
    return UI_LANGUAGE_MENU_LABELS[parse_ui_language(ui_language)]
