# voxtype

Linux Wayland 下的本地语音输入助手。

## 当前状态

- 项目由 [`uv`](https://docs.astral.sh/uv/) 管理，提供可执行的 `voxtype` 命令。
- 已提供 `init`、`daemon`、`toggle` 三个子命令入口；当前已实现 `voxtype init` 的配置生成，以及 YAML 配置加载。`daemon` 与 `toggle` 仍为占位入口，将在后续版本实现。
- 根据 ADR 0001，`init` 还将在后续迭代承担模型下载与系统依赖检查。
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

首次使用前运行 `voxtype init` 生成默认配置：

```bash
uv run voxtype init
```

`init` 在配置文件不存在时创建默认 YAML 配置；如果配置文件已存在，则保持原文件内容不变，不会覆盖你的自定义设置。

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
