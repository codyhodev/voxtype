# Domain Docs

工程技能在探索代码库时应如何消费本仓库的领域文档。

## 探索前先读取

- 仓库根目录的 **`GLOSSARY.md`**，或
- 若存在仓库根目录的 **`GLOSSARY-MAP.md`**：它指向每个上下文各自的 `GLOSSARY.md`，读取与当前主题相关的那些文件。
- **`docs/adr/`**：读取涉及你即将修改区域的 ADR。多上下文仓库中还要检查 `src/<context>/docs/adr/` 里的上下文级决策。

如果这些文件不存在，**静默继续**。不要提示它们缺失，也不要主动建议预先创建。`/domain-modeling` 技能（经由 `/grill-with-docs` 和 `/improve-codebase-architecture` 触达）会在术语或决策真正确定时按需惰性创建它们。

## 文件结构

单上下文仓库（大多数仓库）：

```
/
├── GLOSSARY.md
├── docs/adr/
│   ├── 0001-event-sourced-orders.md
│   └── 0002-postgres-for-write-model.md
└── src/
```

多上下文仓库（根目录存在 `GLOSSARY-MAP.md`）：

```
/
├── GLOSSARY-MAP.md
├── docs/adr/                          ← 系统级决策
└── src/
    ├── ordering/
    │   ├── GLOSSARY.md
    │   └── docs/adr/                  ← 上下文级决策
    └── billing/
        ├── GLOSSARY.md
        └── docs/adr/                  ← 上下文级决策
```

## 使用术语表中的词汇

当输出中需要命名某个领域概念时（issue 标题、重构提案、假设、测试名称等），使用 `GLOSSARY.md` 中定义的术语。不要使用术语表明确避免的同义词。

如果需要的概念还不在术语表中，这是一个信号：要么你在创造项目并不使用的语言（应重新考虑），要么存在真实的术语缺口（记下来交给 `/domain-modeling`）。

## 标记 ADR 冲突

如果你的输出与现有 ADR 冲突，要明确指出来，不要静默覆盖：

> _与 ADR-0007（event-sourced orders）冲突，但值得重新讨论，因为……_
