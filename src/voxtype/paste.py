import subprocess
from dataclasses import dataclass
from typing import Protocol

YDOTOOL_TIMEOUT_SECONDS = 5.0

MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "leftctrl",
    "shift": "leftshift",
    "alt": "leftalt",
    "super": "leftmeta",
    "meta": "leftmeta",
}

KEY_CODES: dict[str, int] = {
    "escape": 1,
    "esc": 1,
    "1": 2,
    "2": 3,
    "3": 4,
    "4": 5,
    "5": 6,
    "6": 7,
    "7": 8,
    "8": 9,
    "9": 10,
    "0": 11,
    "minus": 12,
    "equal": 13,
    "backspace": 14,
    "tab": 15,
    "q": 16,
    "w": 17,
    "e": 18,
    "r": 19,
    "t": 20,
    "y": 21,
    "u": 22,
    "i": 23,
    "o": 24,
    "p": 25,
    "bracketleft": 26,
    "bracketright": 27,
    "enter": 28,
    "return": 28,
    "leftctrl": 29,
    "a": 30,
    "s": 31,
    "d": 32,
    "f": 33,
    "g": 34,
    "h": 35,
    "j": 36,
    "k": 37,
    "l": 38,
    "semicolon": 39,
    "apostrophe": 40,
    "grave": 41,
    "leftshift": 42,
    "backslash": 43,
    "z": 44,
    "x": 45,
    "c": 46,
    "v": 47,
    "b": 48,
    "n": 49,
    "m": 50,
    "comma": 51,
    "period": 52,
    "dot": 52,
    "slash": 53,
    "rightshift": 54,
    "leftalt": 56,
    "space": 57,
    "capslock": 58,
    "f1": 59,
    "f2": 60,
    "f3": 61,
    "f4": 62,
    "f5": 63,
    "f6": 64,
    "f7": 65,
    "f8": 66,
    "f9": 67,
    "f10": 68,
    "f11": 87,
    "f12": 88,
    "rightctrl": 97,
    "rightalt": 100,
    "home": 102,
    "up": 103,
    "pageup": 104,
    "pgup": 104,
    "left": 105,
    "right": 106,
    "end": 107,
    "down": 108,
    "pagedown": 109,
    "pgdn": 109,
    "insert": 110,
    "ins": 110,
    "delete": 111,
    "del": 111,
    "leftmeta": 125,
    "rightmeta": 126,
}


@dataclass(frozen=True, slots=True)
class PasteShortcut:
    keys: tuple[str, ...]


def parse_shortcut(shortcut: object) -> PasteShortcut:
    if not isinstance(shortcut, str):
        raise ValueError(f"无效的粘贴快捷键：{shortcut!r}")
    parts = [part.strip().lower() for part in shortcut.split("+")]
    if not parts or any(not part for part in parts):
        raise ValueError(f"无效的粘贴快捷键：{shortcut!r}")

    keys: list[str] = []
    seen_modifiers: set[str] = set()
    main_keys: list[str] = []
    for part in parts:
        modifier = MODIFIER_ALIASES.get(part)
        if modifier is not None:
            if modifier in seen_modifiers:
                raise ValueError(f"粘贴快捷键包含重复修饰键：{shortcut!r}")
            seen_modifiers.add(modifier)
            keys.append(modifier)
            continue
        if part not in KEY_CODES:
            raise ValueError(f"未知的按键：{part!r}（快捷键 {shortcut!r}）")
        main_keys.append(part)

    if not seen_modifiers:
        raise ValueError(f"粘贴快捷键必须包含至少一个修饰键：{shortcut!r}")
    if len(main_keys) != 1:
        raise ValueError(f"粘贴快捷键必须包含且仅包含一个主键：{shortcut!r}")
    keys.append(main_keys[0])
    return PasteShortcut(tuple(keys))


def build_ydotool_command(shortcut: PasteShortcut) -> list[str]:
    codes = [KEY_CODES[key] for key in shortcut.keys]
    press = [f"{code}:1" for code in codes]
    release = [f"{code}:0" for code in reversed(codes)]
    return ["ydotool", "key", *press, *release]


class Paster(Protocol):
    def paste(self, shortcut: PasteShortcut) -> None: ...


class YdotoolPaster:
    def paste(self, shortcut: PasteShortcut) -> None:
        command = build_ydotool_command(shortcut)
        try:
            result = subprocess.run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=YDOTOOL_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"ydotool 模拟粘贴快捷键失败：{exc}") from exc
        if result.returncode != 0:
            raise RuntimeError(f"ydotool 模拟粘贴快捷键失败：退出码 {result.returncode}")
