# AGENTS.md

PaperLens 是基于 FastAPI + Qdrant + LangGraph + LiteLLM + React 的学术文献研读助手。所有开发与文档统一使用中文（技术术语保留英文）。

## 1. 全程 SDD 研发架构（四层分工）

本项目**全程采用 SDD（Spec-Driven Development，规范驱动开发）**，四类目录各司其职、互不重复：

- **各级 `AGENTS.md`**：维护**上下文按需加载路由**与**行为红线**，让新会话无需全仓扫代码即可精准定位文档与模块。
- **`docs/`**：项目**唯一现行活规格与技术文档中心**（[docs/README.md](docs/README.md)），供开发者与 AI Agent 共用。
- **`.agents/notes/`**：沉淀开发过程中的关键踩坑、根因决策与被否决方案（[.agents/notes/AGENTS.md](.agents/notes/AGENTS.md)）。
- **`.agents/skills/`**（`.claude/skills` 软链接至此）：存放手动触发的原子化开发 Skill。

## 2. 日常协作三大红线（默认对话必守）

平时用户在聊天窗口直接提问题或开发任务时，Agent 按下方路由表读取对应规格后直接干活，并严格遵守：

1. **开发中冻结文档（防反复写改文档）**：任务未完成、未经用户确认效果前，**只改代码与测试**；严禁自动新建临时计划文件，严禁边试错边反复改 `docs/`，严禁自动写 `.agents/notes/`。
2. **严禁误触 Skill**：所有项目级 Skill 均已配置 `disable-model-invocation: true`，**仅允许用户显式输入 `/命令` 触发**，绝不因自然语言聊天自动触发。
3. **不擅自 Commit & 严守架构安全**：改动跑通对应最小验证命令后保留在工作区等待用户确认，严禁自动 `git commit` / `git push`；严格遵守 [CG-G1 / CG-G2](docs/core-guidelines/general.md)（5 条架构依赖铁律 + 多租户隔离 + 严禁提交 `.env`、`data/`、`*.db*` 与私有论文）。

## 3. 上下文按需加载路由（不盲扫全仓）

| 本次任务改动面 | 动手前先读 |
|---|---|
| `backend/` 后端代码与提示词 | [backend/AGENTS.md](backend/AGENTS.md)（内含按子模块的精确 `docs/` 路由表） |
| `frontend/` 前端页面与组件 | [frontend/AGENTS.md](frontend/AGENTS.md)（内含按组件的精确 `docs/` 路由表） |
| `docs/` 项目规格与技术文档 | [docs/AGENTS.md](docs/AGENTS.md) |
| `scripts/` 启动与校验脚本 | [scripts/AGENTS.md](scripts/AGENTS.md) |
| 验证与测试选跑 | [docs/testing.md](docs/testing.md)（按改动面跑最小门禁，只汇报真实执行输出） |

## 4. 显式斜杠命令（按需手动调用，后期可组合）

- **`/help`**：[help](.agents/skills/help/SKILL.md) — 查看研发流程与命令速查
- **`/spec`**：[spec](.agents/skills/spec/SKILL.md) — 动代码前基于 `docs/` 活规格对齐改动方案（默认仅在对话中输出）
- **`/debug`**：[debug](.agents/skills/debug/SKILL.md) — 复杂 Bug 系统化根因排查（先定位真根因再改代码）
- **`/review`**：[review](.agents/skills/review/SKILL.md) — 对当前工作区未提交改动做独立 Code Review 与门禁核查
- **`/sync`**：[sync](.agents/skills/sync/SKILL.md) — 功能确认收口后，一次性同步 `docs/` 活规格并按需记录 `.agents/notes/`
- **`/commit`**：[commit](.agents/skills/commit/SKILL.md) — 安全与上下文门禁检查 + 中文 Conventional Commits 提交

## 5. 维护本文件

`CLAUDE.md` 是指向 `AGENTS.md` 的软链接，修改一律编辑 `AGENTS.md`，并通过 `python3 scripts/verify_agent_context.py` 机械校验。
