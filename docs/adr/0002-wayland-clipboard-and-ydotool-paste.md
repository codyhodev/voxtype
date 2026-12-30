# 使用 wl-clipboard 与 ydotool 完成 Wayland 粘贴

首版仅在 Linux Wayland 运行，粘贴通过 `wl-clipboard` 写入剪贴板，再用 `ydotool`（uinput）模拟可配置的粘贴快捷键（默认 `Ctrl+Shift+V`，可配置为 `Ctrl+V`），粘贴后保留转写文本在剪贴板中不恢复旧内容。`wtype` 主要适用于 wlroots 系合成器，而 `ydotool` 更通用但要求运行 `ydotoold` 并具备 `/dev/uinput` 权限；恢复旧剪贴板存在时序竞争且可能影响粘贴结果，因此不做。
