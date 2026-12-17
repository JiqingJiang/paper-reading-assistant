# 测试与验证策略（Testing Policy）

本文件定义 PaperLens 的测试分层与最小精准验证规则：改动只跑命中改动面的必要门禁，不虚报未运行的检查。

## 测试分层与对应命令

| 层级 | 覆盖内容 | 执行命令 |
|---|---|---|
| 后端静态检查 | Ruff lint 规范 | `cd backend && uv run ruff check app tests` |
| 后端单测与集成 | 架构 5 铁律、上下文门禁、检索/Agent/核验/SSE 契约与回归测试 | `cd backend && LLM_API_KEY="" uv run pytest -q` |
| 前端全套校验 | TypeScript 类型检查、ESLint（0 warnings）、Vitest 单测、Vite 生产构建 | `cd frontend && npm run typecheck && npm run lint && npm run test && npm run build` |
| 离线评测门禁 | `smoke20` 20 题离线检索/引用/拒答指标 | `cd backend && LLM_API_KEY="" RERANK_API_KEY="" EMBEDDING_API_KEY="" uv run python -m app.evals.run --dataset smoke20` |
| Agent 上下文门禁 | 根 `AGENTS.md` 预算、软链接、`.agents/notes/` 树结构、Skill 元数据、相对链接 | `python3 scripts/verify_agent_context.py` |

## 按改动面选择门禁

- 仅改 `backend/`：跑后端静态检查 + 后端 `pytest`；若涉及 `parsing/`、`indexing/`、`retrieval/`、`answering/`、`agent/`、`prompts/`，额外跑 `smoke20` 并对比核心指标。
- 仅改 `frontend/`：跑前端全套校验。
- 仅改 `AGENTS.md`、`.agents/`、`docs/`：跑 `python3 scripts/verify_agent_context.py`。
- 跨前后端改动：同时跑命中层级的命令。

## 测试隔离要求

单测中实例化 `RetrievalPipeline` 时若不需要真实 Qdrant 存储，应注入 stub `vector_store`（如 `vector_store=object()`），避免与本地运行中的 `start.sh` 进程争抢 `backend/data/qdrant/.lock`。
