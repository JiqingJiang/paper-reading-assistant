---
name: sync
disable-model-invocation: true
description: ONLY invoke when the user explicitly runs /sync (or $sync). Do NOT trigger automatically from natural language. After a task is confirmed working, syncs living specs in docs/ with the code and records reusable engineering decisions in .agents/notes/ when warranted.
---

# 收口同步活规格与沉淀开发经验（`/sync`）

当用户确认某次功能开发或 Bug 修复已经完成并显式调用 `/sync` 时，一次性完成**「活规格对齐（`docs/`）」**与**「跨会话经验留痕（`.agents/notes/`）」**，解决“文档与代码脱节”和“新开会话丢失历史经验”两大痛点。

## 执行步骤

### 1. 盘点已定型的代码改动
- 查看当前工作区（`git status -s` / `git diff HEAD`）或用户指定的刚完成改动，遵守 [docs/AGENTS.md](../../../docs/AGENTS.md) 与 [.agents/notes/AGENTS.md](../../notes/AGENTS.md)。

### 2. 按需同步 `docs/` 活规格（全程 SDD 单一事实源）
逐项检查本次代码改动是否改变了以下公开事实（**只改真正受影响的段落，未变的不碰、不硬凑字数**）：
- 新增/重命名了核心模块、目录、数据表或 API 路由 → 同步 [docs/architecture.md](../../../docs/architecture.md)；
- 改变了 PDF 解析、切块、检索、Agent 工具或引用核验逻辑 → 同步 [docs/rag-and-agent.md](../../../docs/rag-and-agent.md)；
- 改变了评测集、指标门禁、Trace 或飞轮机制 → 同步 [docs/evaluation-and-observability.md](../../../docs/evaluation-and-observability.md)；
- 新增了全仓必须遵守的硬性规则或新发现的易复发架构暗坑 → 同步 [docs/core-guidelines/](../../../docs/core-guidelines/README.md) 或 [docs/defensive-patterns/](../../../docs/defensive-patterns/README.md)；
- 改变了启动方式、环境变量或测试命令 → 同步 [docs/development-and-deployment.md](../../../docs/development-and-deployment.md) 或 [docs/testing.md](../../../docs/testing.md)。

### 3. 按需沉淀 `.agents/notes/` 开发过程笔记（宁缺毋滥）
按 [.agents/notes/README.md](../../notes/README.md) 判断本次是否具有**跨会话避坑或架构溯源价值**：
- **跳过不写**：普通小改动、局部 UI/文案调整、一眼看懂的单点小修，直接报告“本次无需新增开发笔记”，绝不制造垃圾文档。
- **值得记录**（跨模块架构取舍、隐蔽联动 Bug 根因、刻意否决了容易踩坑的捷径）：
  1. 先检查 `.agents/notes/YYYYMMDD-*.md` 是否已有同主题旧笔记：若被完全取代，将旧文件移入 `.agents/notes/archived/` 并将其 `Status: active` 改为 `Status: archived`；若为局部补充，可直接更新原笔记或交叉引用。
  2. 新建 `.agents/notes/YYYYMMDD-<kebab-slug>.md`，严格采用紧凑的四段式（`## 问题`、`## 决策`、`## 备选方案`、`## 影响`），直白写清机制与取舍，禁止写流水账或比喻。

### 4. 机械门禁校验与汇报
- 运行 `python3 scripts/verify_agent_context.py`，确保所有 `AGENTS.md`、`docs/`、`.agents/notes/` 格式与相对链接 0 错误。
- 向用户简明汇报：更新了哪些 `docs/` 章节、新增/归档了哪篇 `.agents/notes/`（或为何无需新增），改动保留在工作区待 `/commit` 提交。
