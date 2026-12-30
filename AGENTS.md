# AGENTS.md

## 项目概况

- **voxtype**：语音输入助手。
- 主要开发语言：Python。
- 构建/依赖管理工具：`uv`（初始化项目用 `uv init`，执行脚本用 `uv run ...`，增删依赖用 `uv add` / `uv remove`）。
- 文档首选语言：中文。

## 当前状态

- 项目由 `uv` 管理，源码位于 `src/voxtype/`，测试位于 `tests/`。
- 已实现 YAML 配置加载与 `voxtype init` 的默认配置生成；`daemon` 与 `toggle` 是占位子命令，尚未实现实际功能。
- 依赖：运行时使用 PyYAML；开发依赖包含 pytest。
- 常用命令：`uv run pytest`、`uv run voxtype --help`、`uv run voxtype init`。
- 尚未配置 lint、typecheck 或 CI。

## Agent skills

### Issue tracker

Issues 记录在 GitHub Issues（`codyhodev/voxtype`），使用 `gh` CLI 操作。详见 `docs/agents/issue-tracker.md`。

### Triage labels

使用默认五个 canonical 标签：`needs-triage`、`needs-info`、`ready-for-agent`、`ready-for-human`、`wontfix`。详见 `docs/agents/triage-labels.md`。

### Domain docs

单上下文（single-context）：仓库根目录 `GLOSSARY.md` + `docs/adr/`。详见 `docs/agents/domain.md`。
