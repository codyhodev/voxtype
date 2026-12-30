# Issue Tracker: GitHub

本仓库的 issue 和 spec 记录在 GitHub Issues 中，统一使用 `gh` CLI 操作。

## 约定

- **创建 issue**：`gh issue create --title "..." --body "..."`。多行正文使用 heredoc。
- **读取 issue**：`gh issue view <number> --json number,title,body,labels,comments`。
- **列出 issue**：`gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'`，按需加上 `--label` 和 `--state` 过滤。
- **将 issue 设为另一个 issue 的子 issue**：`gh issue create --parent <parent> ...`，或事后执行 `gh issue edit <parent> --add-sub-issue <child>`（`gh` 2.94+）。旧版 `gh`：`gh api --method POST repos/<owner>/<repo>/issues/<parent>/sub_issues -F sub_issue_id=<child-db-id>`（数据库 id，见下方 **Blocking**）。若不可用子 issue，在子 issue 正文顶部写 `Part of #<parent>`。
- **Blocking**：使用 GitHub 原生的 **issue dependencies**（标准的、UI 可见的表示）。通过 `gh issue create --blocked-by <n>,<n> ...` 或 `gh issue edit <child> --add-blocked-by <blocker>` 添加依赖（`gh` 2.94+）。旧版 `gh`：`gh api --method POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`，其中 `<blocker-db-id>` 是 blocker 的数字 **database id**（`gh api repos/<owner>/<repo>/issues/<n> --jq .id`，_不是_ `#number` 或 `node_id`）。依赖功能不可用时，在子 issue 正文顶部写 `Blocked by: #<n>, #<n>`。所有 blocker 都关闭后，该 ticket 才算 unblocked。
- **统计未关闭的 blocker**：`gh api repos/<owner>/<repo>/issues/<n> --jq .issue_dependencies_summary.blocked_by`（只计算未关闭的 blocker；0 表示可开始）。`gh issue view <n> --json blockedBy` 会同时列出已关闭的 blocker，需要过滤：`--jq '[.blockedBy.nodes[] | select(.state == "OPEN")] | length'`。
- **评论 issue**：`gh issue comment <number> --body "..."`。
- **添加 / 移除标签**：`gh issue edit <number> --add-label "..."` / `--remove-label "..."`。
- **关闭**：先发布说明 `gh issue comment <number> --body "..."`，再执行 `gh issue close <number>`。注意：对已关闭的 issue 执行 `gh issue close --comment` 会丢弃评论但仍返回 0。

`gh` 会根据 `git remote -v` 自动推断仓库。只向用户自己的仓库提交 issue，除非用户拥有 `mattpocock/skills`，否则不要向该仓库提交 issue。在 fork 中，`gh` 可能默认指向 upstream 父仓库；因此每次会话首次执行 `gh issue create` 之前，先用 `gh repo view --json nameWithOwner` 检查目标仓库，若不属于用户本人则先向用户确认。

## Pull requests as a triage surface

**PRs as a request surface: no.** _（若本仓库将外部 PR 视为功能请求，改为 `yes`；`/triage` 会读取该开关。）_

设为 `yes` 时，PR 与 issue 走相同的标签和状态流程，命令改用对应的 `gh pr` 等价操作：

- **读取 PR**：`gh pr view <number>`，然后 `gh pr view <number> --comments`（非 TTY 环境下 `--comments` 只打印评论、不打印正文），diff 用 `gh pr diff <number>`。
- **列出待 triage 的外部 PR**：`gh api --paginate 'repos/{owner}/{repo}/pulls?state=open' --jq '.[] | select(.author_association | IN("OWNER","MEMBER","COLLABORATOR") | not) | {number, title, author: .user.login, author_association, labels: [.labels[].name]}'`。
- **评论 / 打标签 / 关闭**：`gh pr comment`、`gh pr edit --add-label`/`--remove-label`、`gh pr close`。

GitHub 的 issue 和 PR 共用同一编号空间，单独看到 `#42` 时可能是两者之一：先用 `gh pr view 42` 解析，失败再回退到 `gh issue view 42`。

## 当技能要求“发布到 issue tracker”

创建 GitHub issue。

## 当技能要求“获取对应 ticket”

按上面的 **读取 issue** 方式读取。

## Wayfinder 操作

供 `/wayfinder` 使用。**map** 是一个 issue，**子 issue** 作为 ticket。

- **Map**：一个带 `wayfinder:map` 标签的 issue，包含 Notes / Decisions-so-far / Fog 正文。`gh issue create --label wayfinder:map`。
- **子 ticket**：将 issue 作为 map 的 GitHub sub-issue 关联（见 **将 issue 设为另一个 issue 的子 issue**）。若不可用子 issue，把子 issue 加到 map 正文的 task list 中，并在子 issue 正文顶部写 `Part of #<map>`。标签：`wayfinder:<type>`（`research`/`prototype`/`grilling`/`task`）。被认领后将该 ticket 分配给执行者。
- **Blocking**：见 **约定** 中的 **Blocking**。
- **Frontier 查询**：按 map 顺序列出 map 下仍开启、无 assignee、无未关闭 blocker 的子 issue，第一个即为下一个要做的。`gh api --paginate repos/{owner}/{repo}/issues/<map>/sub_issues --jq '.[] | select(.state == "open" and (.assignees | length) == 0 and .issue_dependencies_summary.blocked_by == 0) | "#\(.number) \(.title)"'`。若不可用子 issue，则从 map 的 task list 读取子 issue，并剔除已有 assignee 或 `Blocked by` 行中仍有未关闭 issue 的项。
- **认领**：`gh issue edit <n> --add-assignee @me`，这是本会话的第一次写操作。
- **解决**：`gh issue comment <n> --body "<answer>"`，然后 `gh issue close <n>`，再在 map 的 `## Decisions so far` 标题下追加一条上下文指针（要点 + 链接）。
