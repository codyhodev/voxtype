# voxtype

Linux Wayland 下的本地语音输入助手。

## 当前状态

- 项目由 [`uv`](https://docs.astral.sh/uv/) 管理，提供可执行的 `voxtype` 命令。
- 已提供 `init`、`daemon`、`toggle` 三个子命令入口；当前已实现 `voxtype init` 的配置生成、FunASR 模型下载与系统依赖检查，以及 YAML 配置加载。`daemon` 与 `toggle` 仍为占位入口，将在后续版本实现。
- 已配置 ruff、mypy 与 GitHub Actions CI 检查。

## 环境要求

- Linux（面向 Wayland 桌面）
- Python 3.12 或更高版本
- `uv`

## 安装与运行

在仓库根目录执行：

```bash
uv sync
uv run voxtype --help
```

首次使用前必须执行一次 `voxtype init`：

```bash
uv run voxtype init
```

`init` 会依次完成以下工作：

1. 在配置文件不存在时创建默认 YAML 配置；如果配置文件已存在，则保持原文件内容不变，不会覆盖你的自定义设置。
2. 按配置中的 `model` 值下载 FunASR 模型（默认使用 ModelScope 缓存，需要网络）。
3. 检查 `pw-record`、`wl-copy`、`ydotool`、`ydotoold` 四个系统前置命令；若存在缺失项，会逐项输出缺失命令与可操作提示，并返回非零退出码。

## 系统前置条件

除了 Python 与 `uv`，还需要准备以下系统组件：

- **PipeWire**：提供 `pw-record`，用于录制语音片段。
- **wl-clipboard**：提供 `wl-copy`，用于将转写文本写入 Wayland 剪贴板。
- **ydotool**：提供 `ydotool` 与 `ydotoold`，用于模拟粘贴快捷键。
- **`ydotoold` 守护进程与 `/dev/uinput` 权限**：使用前需确保当前用户可以读写 `/dev/uinput`，并已手动启动 `ydotoold`（例如执行 `ydotoold &`）。voxtype 不会自动启动、管理 `ydotoold` 或进行权限提权；`voxtype init` 只检查命令是否存在，不会校验守护进程是否运行或权限是否就绪。

如果 `/dev/uinput` 权限不足，可按系统策略通过 udev 规则或临时调整权限，例如：

```bash
sudo chmod 666 /dev/uinput
```

重启后该权限可能需要重新设置，建议根据发行版配置持久化的 udev 规则。

## 开发检查

提交前运行以下检查：

```bash
uv run ruff check
uv run ruff format --check
uv run mypy src tests
uv run pytest
```

CI 会在推送到 `main` 与创建 pull request 时运行相同检查。

## 配置

默认配置路径为：

- 设置了 `XDG_CONFIG_HOME` 时：`$XDG_CONFIG_HOME/voxtype/config.yaml`
- 未设置 `XDG_CONFIG_HOME` 时：`~/.config/voxtype/config.yaml`

`voxtype init` 生成的默认配置如下：

```yaml
paste_shortcut: ctrl+shift+v
device: cpu
model: iic/SenseVoiceSmall
language: auto
audio_target: auto
notifications: true
ui_language: zh
```

配置项说明：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `paste_shortcut` | `ctrl+shift+v` | 粘贴快捷键：voxtype 模拟发出的按键组合，支持 `ctrl+shift+v`、`ctrl+v` 等组合。 |
| `device` | `cpu` | FunASR 推理设备，可使用 `cpu`、`cuda` 或带编号的设备（如 `cuda:0`）。 |
| `model` | `iic/SenseVoiceSmall` | FunASR 模型 ID，可替换为其他模型。 |
| `language` | `auto` | 转写语言，`auto` 表示自动判断，也可固定为指定语言。 |
| `audio_target` | `auto` | PipeWire 采集目标，`auto` 表示自动选择音频源。 |
| `notifications` | `true` | 是否在失败时发送桌面通知。 |
| `ui_language` | `zh` | 托盘菜单语言，支持 `zh` 与 `en`。 |
