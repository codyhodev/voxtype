# AGENTS.md

## 项目概况

- **voxtype**：语音输入助手。
- 主要开发语言：Python。
- 构建/依赖管理工具：`uv`（初始化项目用 `uv init`，执行脚本用 `uv run ...`，增删依赖用 `uv add` / `uv remove`）。
- 文档首选语言：中文。

## 当前状态

- 实现进度、常用运行命令与开发检查命令以 `README.md` 为唯一事实来源。

## Agent skills

### Issue tracker

Issues 记录在 GitHub Issues（`codyhodev/voxtype`），使用 `gh` CLI 操作。详见 `docs/agents/issue-tracker.md`。

### Triage labels

使用默认五个 canonical 标签：`needs-triage`、`needs-info`、`ready-for-agent`、`ready-for-human`、`wontfix`。详见 `docs/agents/triage-labels.md`。

### Domain docs

单上下文（single-context）：仓库根目录 `GLOSSARY.md` + `docs/adr/`。详见 `docs/agents/domain.md`。

### 第三方集成约定

涉及 `dbus-next`、FunASR/PyTorch、`wl-clipboard`（`wl-copy`/`wl-paste`）、`ydotool` 或 `pw-record` 的调用方式时，先读 `docs/agents/integrations.md`（本地源码位置、mypy ignore、`wl-copy` fork、`ydotool` 模拟粘贴与 SenseVoice 富标签等约定）。
