# 由桌面环境负责全局快捷键并通过 D-Bus 触发 daemon

Wayland 没有跨合成器的全局快捷键 API，应用自行监听键盘需要额外权限且容易把热键泄漏给前台应用。因此由桌面环境注册快捷键并执行 `voxtype toggle`，通过 session D-Bus 调用用户手动启动的常驻 `voxtype daemon` 的 `Toggle` 方法；不使用 systemd 管理自动启动。`voxtype init` 负责首次创建配置、下载模型和检查前置依赖，daemon 启动时加载模型并常驻内存。

## Considered Options

- 使用 `evdev` 全局监听键盘：需要 `input` 组权限以及 grab/重新注入按键，复杂且可能将热键泄漏给前台应用。
- 使用 `xdg-desktop-portal` 的 GlobalShortcuts：各桌面支持不一致，调试成本高。
