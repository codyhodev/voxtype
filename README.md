# voxtype

Linux Wayland 下的本地语音输入助手。

## 当前状态

- 项目由 [`uv`](https://docs.astral.sh/uv/) 管理，提供可执行的 `voxtype` 命令。
- 已提供 `init`、`daemon`、`toggle` 三个子命令：`voxtype init` 负责配置生成、FunASR 模型下载与系统依赖检查；`voxtype daemon` 作为手动启动的前台常驻进程加载配置和 FunASR 模型，并通过 session D-Bus 暴露 `Toggle()` 方法；`voxtype toggle` 通过 D-Bus 触发一次**听写会话**，完成 PipeWire 录音、FunASR 离线**转写**、把**转写文本**写入剪贴板，再通过 `ydotool` 模拟配置的**粘贴快捷键**自动粘贴到当前光标位置。
- 模型加载、录音、**转写**或粘贴失败时，默认通过 Freedesktop 通知服务（`org.freedesktop.Notifications`）发送包含错误信息的桌面通知；可在配置中设置 `notifications: false` 关闭。
- `voxtype daemon` 通过 session D-Bus 直接实现 SNI（`org.kde.StatusNotifierItem`）托盘图标，固定启用且不依赖 GTK/Qt/pystray 等 GUI 工具包；图标反映**听写会话**的空闲、录音中、转写/粘贴中三种状态，左键点击不执行任何动作，右键菜单只保留“退出”和“重启”。缺少 SNI host 时 daemon 仍正常运行。
- 已配置 ruff、mypy 与 GitHub Actions CI 检查。

## 环境要求

- Linux（面向 Wayland 桌面）
- Python 3.12 或更高版本
- `uv`
- PyTorch：FunASR 推理所需的运行时依赖，已按 CPU / CUDA 区分为 `uv` 可选依赖 extras：
  - `cpu`：从 PyTorch CPU 索引安装 `torch` 与 `torchaudio`，适合使用 `device: cpu`。
  - `cuda`：从 PyTorch CUDA 12.6 索引安装 `torch` 与 `torchaudio`，适合使用 `device: cuda` 或 `device: cuda:0`。

## 安装与运行

在仓库根目录执行：

按推理设备选择对应 extra 安装依赖：

```bash
# CPU 推理
uv sync --extra cpu

# 或 CUDA 12.6 GPU 推理
uv sync --extra cuda

uv run voxtype --help
```

`cpu` 与 `cuda` 两个 extra 互斥，不能同时安装；之后通过 `uv run ...` 执行命令时会保留已安装的 extra。

也可以把 `voxtype` 安装为全局 `uv` 工具。`uv tool install ./` 不会安装可选 extra，必须显式指定与推理设备匹配的 extra，否则运行时会因缺少 PyTorch 失败：

```bash
# CPU 推理
uv tool install './[cpu]'

# 或 CUDA 12.6 GPU 推理
uv tool install './[cuda]'

voxtype --help
```

已安装过缺少 PyTorch 的版本时，用相同命令加上 `--force` 重装（例如 `uv tool install --force './[cpu]'`）。

首次使用前必须执行一次 `voxtype init`：

```bash
uv run voxtype init
```

`init` 会依次完成以下工作：

1. 在配置文件不存在时创建默认 YAML 配置；如果配置文件已存在，则保持原文件内容不变，不会覆盖你的自定义设置。
2. 按配置中的 `model` 值下载 FunASR 模型（默认使用 ModelScope 缓存，需要网络）。
3. 检查 `pw-record`、`wl-copy`、`ydotool`、`ydotoold` 四个系统前置命令；若存在缺失项，会逐项输出缺失命令与可操作提示，并返回非零退出码。
4. 检查 PyTorch 是否可用；若缺失，会输出按推理设备选择 `cpu` / `cuda` extra 的 `uv sync` 与 `uv tool install` 安装命令，并返回非零退出码。

## 使用流程

首次使用前先执行一次 `voxtype init`，然后在单独的终端或由桌面会话手动启动前台常驻进程：

```bash
uv run voxtype daemon
```

daemon 启动时会读取 YAML 配置并立即加载 FunASR 模型到进程内复用；启动阶段不会重复执行系统依赖预检。若模型加载失败，daemon 会向标准错误输出原因，并在 `notifications: true` 时发送桌面通知，随后以非零退出码退出；缺少 PyTorch 时错误信息会提示使用对应的 `cpu` / `cuda` extra 重新安装。模型加载完成后，在另一个终端或通过桌面快捷键触发听写：

```bash
uv run voxtype toggle
```

一次**听写会话**的使用方式：

1. 第一次触发 `voxtype toggle`：daemon 使用 `pw-record` 按配置的 `audio_target` 开始录制单个**语音片段**（16kHz、单声道、16 位 WAV 临时文件）。
2. 再次触发 `voxtype toggle`：停止录音并进入**转写**，使用 FunASR 按配置的 `model`、`language`、`device` 离线处理该语音片段，再通过 `wl-copy` 把非空的**转写文本**写入剪贴板。
3. 写入并确认剪贴板就绪后，会话进入**粘贴中**，通过 `ydotool` 模拟配置的 `paste_shortcut`（默认 `Ctrl+Shift+V`，可配置为 `Ctrl+V` 等组合）把**转写文本**粘贴到当前光标位置；粘贴完成后回到空闲态，剪贴板继续保留**转写文本**，不会恢复旧内容。
4. **转写**与**粘贴中**期间再次触发会被忽略。录音启动或采集失败、**转写**失败、剪贴板写入或就绪失败、粘贴失败时，daemon 不会崩溃，记录日志并在 `notifications: true` 时发送桌面通知，随后回到空闲态。录音过短、静音或**转写文本**为空时静默结束并回到空闲态，不修改剪贴板、不发送通知；临时语音片段文件会在会话结束或失败后清理。

## D-Bus 接口与桌面快捷键绑定

`voxtype daemon` 在 session D-Bus 上暴露以下接口，`voxtype toggle` 内部即调用该 `Toggle()` 方法，调用会立即返回，实际听写会话异步执行：

- 服务名：`io.github.codyhodev.Voxtype`
- 对象路径：`/io/github/codyhodev/Voxtype`
- 接口：`io.github.codyhodev.Voxtype`
- 方法：`Toggle()`（无参数、无返回值）

也可以不经过 `voxtype toggle`，直接用 D-Bus 工具或桌面快捷键命令触发：

```bash
gdbus call --session \
  --dest io.github.codyhodev.Voxtype \
  --object-path /io/github/codyhodev/Voxtype \
  --method io.github.codyhodev.Voxtype.Toggle

dbus-send --session --type=method_call \
  --dest=io.github.codyhodev.Voxtype \
  /io/github/codyhodev/Voxtype \
  io.github.codyhodev.Voxtype.Toggle
```

在桌面环境中为 `voxtype toggle` 绑定一个**桌面快捷键**即可开始/停止听写。若不希望依赖当前目录，可把快捷命令写为仓库绝对路径（例如 `uv run --directory /path/to/voxtype voxtype toggle`），或使用已安装的 `voxtype toggle` 可执行文件：

- **KDE Plasma**：系统设置 → 快捷键 → 自定义快捷键 → 新建 → 命令或脚本，填入 `uv run --directory /path/to/voxtype voxtype toggle` 或 `voxtype toggle`，再绑定你偏好的按键组合。
- **GNOME**：设置 → 键盘 → 查看及自定义快捷键 → 自定义快捷键，名称填写 `voxtype toggle`，命令填写上述命令，再绑定按键。
- **Sway**：在配置文件中添加 `bindsym $mod+d exec voxtype toggle`（按需替换按键组合）。
- **Hyprland**：在配置文件中添加 `bind = SUPER, D, exec, voxtype toggle`（按需替换按键组合）。

示例命令假设 `voxtype` 已在环境的 `PATH` 中；若在仓库内通过 `uv run` 使用，请使用带 `--directory` 的绝对路径形式。

## 系统托盘（SNI）与前置条件

`voxtype daemon` 随进程固定启用托盘图标，没有启用/禁用配置项。托盘通过 session D-Bus 注册 `org.kde.StatusNotifierItem`（对象路径 `/StatusNotifierItem`）与 `com.canonical.dbusmenu`（对象路径 `/StatusNotifierMenu`），并向 `org.kde.StatusNotifierWatcher` 注册：

- 图标随**听写会话**状态切换：空闲、录音中、转写/粘贴中三态可区分。
- 左键点击托盘图标不执行任何动作，不会触发**听写会话**。
- 右键菜单只提供“退出”和“重启”，菜单文字由 `ui_language` 决定：`zh` 显示“退出”/“重启”，`en` 显示“Quit”/“Restart”；菜单不提供触发**听写会话**或修改配置的入口。
- 选择“退出”：停止 daemon，取消当前**听写会话**并丢弃**语音片段**，清理临时音频与子进程，释放 D-Bus 服务名与 SNI 注册后退出进程。
- 选择“重启”：无论当前处于空闲、录音中、**转写**还是**粘贴中**，都会取消当前**听写会话**并丢弃**语音片段**，清理临时音频与子进程，释放 D-Bus 服务名与 SNI 注册，然后重新执行 daemon 进程，以重新加载配置与模型并重新注册 D-Bus 与 SNI。
- 桌面不存在 `org.kde.StatusNotifierWatcher`（SNI host）时 daemon 仍正常运行；若 host 稍后出现，daemon 会自动补注册托盘。

托盘依赖桌面环境提供 SNI host：

- **KDE Plasma** 原生支持 SNI host，无需额外组件。
- **GNOME** 通常需要安装并启用 AppIndicator / KStatusNotifierItem 扩展（例如 “AppIndicator and KStatusNotifierItem Support”），否则不会显示托盘图标。
- 其他支持 SNI 的桌面或状态栏（如部分 Waybar 配置）也可作为 SNI host；没有 host 时不会影响 `voxtype toggle` 和 daemon 的其他功能。

## 系统前置条件

除了 Python 与 `uv`，还需要准备以下系统组件：

- **PipeWire**：提供 `pw-record`，用于录制语音片段。
- **wl-clipboard**：提供 `wl-copy` 与 `wl-paste`，分别用于将**转写文本**写入 Wayland 剪贴板，以及确认新**转写文本**已成为剪贴板内容后再触发粘贴；缺少 `wl-paste` 时无法确认剪贴板就绪，粘贴会失败。
- **ydotool**：提供 `ydotool` 与 `ydotoold`，用于在剪贴板就绪后模拟配置的**粘贴快捷键**（默认 `Ctrl+Shift+V`）。
- **`ydotoold` 守护进程与 `/dev/uinput` 权限**：使用前需确保当前用户可以读写 `/dev/uinput`，并已手动启动 `ydotoold`（例如执行 `ydotoold &`）。未启动 `ydotoold` 或权限不足时粘贴会失败，daemon 会记录日志并回到空闲态而不会崩溃。voxtype 不会自动启动、管理 `ydotoold` 或进行权限提权；`voxtype init` 只检查命令是否存在，不会校验守护进程是否运行或权限是否就绪。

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

CI 会在推送到 `main` 与创建 pull request 时运行相同检查；CI 不安装 PyTorch extra，也不运行真实模型加载检查。

安装好对应的 PyTorch extra 并执行 `voxtype init` 后，可以手动运行一次真实的 FunASR 模型加载冒烟检查（不在 CI 中运行）：

```bash
VOXTYPE_RUN_MODEL_SMOKE=1 uv run pytest tests/test_model_smoke.py
```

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
| `paste_shortcut` | `ctrl+shift+v` | **粘贴快捷键**：voxtype 通过 `ydotool` 模拟发出的按键组合，由至少一个修饰键（`ctrl`、`shift`、`alt`、`super`/`meta`）与一个主键组合而成，支持 `ctrl+shift+v`、`ctrl+v` 等。 |
| `device` | `cpu` | FunASR 推理设备，可使用 `cpu`、`cuda` 或带编号的设备（如 `cuda:0`）。 |
| `model` | `iic/SenseVoiceSmall` | FunASR 模型 ID，可替换为其他模型。 |
| `language` | `auto` | 转写语言，`auto` 表示自动判断，也可固定为指定语言。 |
| `audio_target` | `auto` | PipeWire 采集目标，`auto` 表示自动选择音频源。 |
| `notifications` | `true` | 是否在模型加载、录音、**转写**或粘贴失败时通过 `org.freedesktop.Notifications` 发送桌面通知；设为 `false` 时抑制所有错误通知。空**语音片段**与空**转写文本**始终保持静默。 |
| `ui_language` | `zh` | 托盘右键菜单语言，支持 `zh`（“退出”/“重启”）与 `en`（“Quit”/“Restart”）；其他值会在 `init`/`daemon` 读取配置时报告配置错误。 |

## 错误通知

- `voxtype daemon` 通过 session D-Bus 调用 Freedesktop 通知服务 `org.freedesktop.Notifications` 的 `Notify` 方法发送错误通知，通知正文包含失败阶段与具体原因，例如“转写失败：……”“剪贴板就绪失败：……”“粘贴失败：……”。
- 会触发通知的失败包括：模型加载失败、录音启动或停止/音频采集失败、**转写**失败、剪贴板写入或就绪失败、粘贴失败。模型加载失败时 daemon 发送通知后仍会以非零状态退出，并在标准错误中输出原因。
- `notifications: false` 时，上述所有失败（包括模型加载失败）都不会发送桌面通知。
- 正常流程、录音过短、静音、空**转写文本**或模型无语音时保持静默，不发送通知。
- 通知服务不可用或发送通知本身失败时，不会导致 daemon 崩溃或阻塞**听写会话**完成；失败原因仍会记录到日志。
