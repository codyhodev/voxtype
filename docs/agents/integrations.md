# 第三方集成约定

当本次改动涉及 `dbus-next`、FunASR、`wl-clipboard`（`wl-copy`/`wl-paste`）、`ydotool` 或 `pw-record` 的调用方式时，先阅读本文件。第三方包源码位于 `.venv/lib/python3.12/site-packages/`（执行 `uv sync` 后），遇到行为不确定时先查本地源码与契约测试。

## D-Bus（`dbus-next`）

- 使用异步 `dbus_next.aio.message_bus.MessageBus`；daemon 启动、注册服务名和关闭逻辑在 `src/voxtype/dbus_daemon.py`。
- `ServiceInterface` 的 `@method()` 装饰器在 mypy strict 下没有类型信息，需要 `# type: ignore[untyped-decorator]`。
- `MessageBus.disconnect()` 与 `wait_for_disconnect()` 在 `dbus-next` 中缺少类型标注，调用处加 `# type: ignore[no-untyped-call]`。
- `Toggle()` 必须立即返回：在方法内用 `asyncio.create_task` 调度后台听写任务，并保留任务引用直到完成。
- 契约测试在 `tests/test_dbus_daemon.py` 中启动私有 `dbus-daemon --session`，不依赖用户当前桌面会话总线。

## FunASR / PyTorch

- `funasr` 在 PyPI 上未声明 PyTorch 依赖，且缺少类型存根；导入处使用 `# type: ignore[import-untyped]`。
- PyTorch 通过仓库的 `cpu` / `cuda` extras 安装，来源固定在 `pyproject.toml` 的 `[tool.uv.sources]` 与 `[tool.uv.index]` 中；不要再执行 `uv pip install torch`，也不要让 CI 安装 extra。
- `AutoModel` 只在 `FunASRTranscriber.load()` 中加载一次并在后续**转写**复用；`generate(input=..., language=...)` 返回 `list[dict[str, str]]`，取 `text` 字段拼接。
- `iic/SenseVoiceSmall` 的输出包含 `<|zh|><|NEUTRAL|><|Speech|>...` 一类富文本标签，且 `<|nospeech|>` 表示无语音；处理逻辑集中在 `src/voxtype/transcriber.py`，交给 `funasr.utils.postprocess_utils.rich_transcription_postprocess` 前先移除除语言标签外的所有富标签，避免情绪/事件标签被转成表情符号进入**转写文本**。
- 真实模型加载冒烟检查由 `tests/test_model_smoke.py` 提供，仅在设置 `VOXTYPE_RUN_MODEL_SMOKE=1` 时运行，不在 CI 中执行。
- 通过 `uv tool install ./` 安装不会包含可选 extra，因此 README 明确全局工具需使用 `uv tool install './[cpu]'` 或 `'./[cuda]'`；`voxtype init` 通过 `PyTorchDependencyChecker` 提前检查 PyTorch，`FunASRTranscriber.load()` 会把 FunASR 抛出的缺少 `torch` 的 `ModuleNotFoundError` 转换为包含对应安装命令的中文 `RuntimeError`。
- **转写**在守护线程中执行，取消**听写会话**（退出或重启）时不必等待阻塞中的**转写**调用返回；临时**语音片段**仍会在会话取消后立即清理。

## `wl-copy`

- 真实 `wl-copy` 会 fork 后台进程继续持有继承的 stdout/stderr；如果以管道捕获输出（例如 `capture_output=True`），`subprocess.run` 可能等待子进程关闭 fd 而挂起。
- `src/voxtype/clipboard.py` 因此把 `stdout` 与 `stderr` 设为 `subprocess.DEVNULL`，并在清空或写入剪贴板失败时抛出 `RuntimeError`。
- `WlClipboard.write()` 在写入新**转写文本**前先执行 `wl-copy --clear` 清空旧选区，避免旧剪贴板内容恰好与新文本相同时被误判为已就绪。
- `wl-copy` 父进程可能在后台子进程真正取得 Wayland selection 之前就退出；`WlClipboard.wait_until_ready(text)` 通过轮询 `wl-paste --no-newline` 并比对输出确认新**转写文本**已成为当前剪贴板内容，超时或缺少 `wl-paste` 时抛出 `RuntimeError`，轮询的单次超时不会超过整体期限。
- 契约测试的假 `wl-copy` 会 fork 一个短暂持有输出 fd 的子进程，见 `tests/test_clipboard.py` 的 `test_wl_clipboard_does_not_wait_for_wl_copy_background_process`。

## `ydotool`

- 粘贴快捷键解析与 `ydotool` 调用集中在 `src/voxtype/paste.py`：`parse_shortcut` 支持 `ctrl`/`shift`/`alt`/`super` 等修饰键加一个主键并返回校验后的 `PasteShortcut` 类型，`build_ydotool_command` 生成 `ydotool key <keycode>:1 ... <keycode>:0 ...`（按下顺序与逆序释放）。
- `YdotoolPaster.paste()` 将 `stdout`/`stderr` 设为 `subprocess.DEVNULL`，设置超时，并在命令缺失、超时或非零退出时抛出 `RuntimeError`。
- `DictationService` 只在**转写文本**写入剪贴板并确认就绪后进入**粘贴中**状态再调用粘贴；粘贴失败记录日志并回到空闲态，剪贴板继续保留**转写文本**。`quit()` 在**粘贴中**会等待当前粘贴调用完成后再回到空闲态。

## Freedesktop 桌面通知（`org.freedesktop.Notifications`）

- `src/voxtype/notifications.py` 定义 `Notifier.notify(message)` 端口与 `FreedesktopNotifier` 适配器；适配器使用 `dbus-next` 的异步 `MessageBus`，在同步方法内通过 `asyncio.run()` 调用 `org.freedesktop.Notifications.Notify`，签名固定为 `susssasa{sv}i`（`app_name="voxtype"`、`summary="voxtype"`、正文为错误信息、无动作、`expire_timeout=-1`），超时覆盖 D-Bus 连接与调用；`notify_safely()` 统一吞掉通知失败并记录日志。
- `DictationService` 在录音启动/停止、**转写**、剪贴板写入、剪贴板就绪或粘贴失败时发送对应阶段的错误信息；失败时先回到空闲态并清理**语音片段**，再发送通知；`notifications: false` 时抑制通知，空**语音片段**与空**转写文本**不发送通知。
- `_handle_daemon` 在模型加载失败时按 `notifications` 配置发送通知，然后仍以非零状态退出。
- 测试使用 fake `Notifier`；`tests/test_notifications.py` 在私有 `dbus-daemon` session bus 上导出假的 `org.freedesktop.Notifications` 服务验证适配器契约，不依赖真实桌面通知服务。

## SNI 托盘（`org.kde.StatusNotifierItem`）

- `src/voxtype/tray.py` 直接使用 `dbus-next` 在 daemon 已有的 session D-Bus 连接上实现 SNI 与 DBusMenu，不引入 GTK/Qt/pystray；`StatusNotifierItem` 导出在 `/StatusNotifierItem`，菜单导出在 `/StatusNotifierMenu`（`com.canonical.dbusmenu`），并请求 `org.kde.StatusNotifierItem-<pid>-1` 服务名后向 `org.kde.StatusNotifierWatcher` 的 `RegisterStatusNotifierItem` 注册。
- 托盘图标使用内嵌生成的 ARGB32 `IconPixmap`（同时提供区分状态的 `IconName`），三态为 `TrayState.IDLE`、`TrayState.RECORDING`、`TrayState.BUSY`；`tray_state_for_dictation()` 将 `DictationState` 的 `TRANSCRIBING`/`PASTING` 映射为 `BUSY`。
- `DictationService` 通过 `add_state_listener()` 通知状态变化，`run_daemon()` 创建 `SniTray`、订阅状态并把 `set_state()` 接到托盘；左键 `Activate()` 等 SNI 方法为空操作，右键菜单只含“退出”（停止 daemon）与“重启”（清理后通过 `cli.py` 中可注入的进程重启适配器重新执行 daemon，以重新加载配置和模型并重新注册 D-Bus/SNI），标签随 `ui_language` 切换。
- 菜单声明 `com.canonical.dbusmenu` 版本 3 后，GTK/Waybar 等 `libdbusmenu` 客户端点击菜单项会调用 `EventGroup(a(isvu))` 而不是旧版 `Event(isvu)`；`TrayMenu` 必须同时实现两者并共用同一套菜单动作分发逻辑，否则真实桌面点击“退出”/“重启”无反应（旧的私有总线测试只调用 `Event` 会漏掉该问题）。
- 没有 SNI host 时 `SniTray.start()` 不得抛出异常或阻塞 daemon；它会 `AddMatch` 监听 `org.freedesktop.DBus.NameOwnerChanged`，host 稍后出现时自动重新注册；`stop()` 清理消息处理器、待处理注册任务与导出对象，并显式释放 SNI 服务名；`run_daemon()` 清理时取消**听写会话**、释放主 D-Bus 服务名后断开连接。
- 契约测试在 `tests/test_tray.py` 中复用私有 `dbus-daemon --session`，用假 `org.kde.StatusNotifierWatcher` 验证注册、三态属性、菜单动作、左键无动作及无 host/延迟出现 host 的容忍行为，不依赖真实桌面。

## `pw-record`

- 录音器在 `src/voxtype/recorder.py` 中以 `pw-record` 输出 16kHz、单声道、16 位 WAV；停止录音通过向子进程发送 `SIGINT` 完成，录音文件由 `DictationService` 在会话结束或失败后清理。
- 真实 `pw-record` 会在启动时把输出文件名打印到 stderr，捕获 `SIGINT`/`SIGTERM` 后以退出码 1 结束；因此只有在本进程主动中断、退出码为 1 且 stderr 只有该文件名（或为空）时才算正常停止，进程提前失败或 stderr 附带错误信息仍按录音失败处理，见 `tests/test_recorder.py`。
- 录音过短、静音与空转写都静默回到空闲态且不修改剪贴板；相关契约与状态机测试分别在 `tests/test_recorder.py` 与 `tests/test_dictation.py`。
