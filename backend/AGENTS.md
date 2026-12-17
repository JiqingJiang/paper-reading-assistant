# AGENTS.md — Backend 上下文加载路由

修改 `backend/` 前，按下方路由**只读与本次任务相关的规格文档**，不在本文件重复抄写业务规则，也不盲目扫描无关源码目录。

## 1. 基础必读（每次改后端必看，篇幅极短）

- 通用与后端编号红线：[general.md](../docs/core-guidelines/general.md)（`CG-G1`～`CG-G5`）、[backend.md](../docs/core-guidelines/backend.md)（`CG-B1`～`CG-B5`）
- 架构分层与后端目录地图：[architecture.md](../docs/architecture.md)（§2.1 依赖铁律 + §2.2 代码目录地图）

## 2. 按改动子目录按需加读

| 改动目录 / 模块 | 必读规格与防御模式 |
|---|---|
| `app/api/routers/`、`app/services/`、`app/db/`、`app/workers/` | [architecture.md](../docs/architecture.md)（§3 任务队列、§4 LiteLLM 调度、§5 表与接口）+ [defensive-patterns/general.md](../docs/defensive-patterns/general.md) |
| `app/parsing/`、`app/indexing/`、`app/adapters/parsers/` | [rag-and-agent.md](../docs/rag-and-agent.md)（§1 解析与切块）+ [evaluation-and-observability.md](../docs/evaluation-and-observability.md)（§5 版面回归） |
| `app/retrieval/`、`app/agent/`、`app/answering/`、`app/adapters/{llm,embedding,rerank,vectorstore}/` | [rag-and-agent.md](../docs/rag-and-agent.md)（§2～§4）+ [defensive-patterns/retrieval-and-qa.md](../docs/defensive-patterns/retrieval-and-qa.md) |
| `app/prompts/` | [core-guidelines/prompt.md](../docs/core-guidelines/prompt.md)（`CG-P1`～`CG-P3`）+ [rag-and-agent.md](../docs/rag-and-agent.md)（§4） |
| `app/adapters/security/`、鉴权与多租户过滤 | [security-and-privacy.md](../docs/security-and-privacy.md) |
| `app/evals/`、Trace 监控与数据飞轮 | [evaluation-and-observability.md](../docs/evaluation-and-observability.md) |

## 3. 历史踩坑检索与验证门禁

- **先查历史经验**：列出 `../.agents/notes/` 下的文件名，仅点开与本次模块相关的笔记，避免重踩已否决方案（详见 [../.agents/notes/AGENTS.md](../.agents/notes/AGENTS.md)）。
- **最小验证门禁**：按 [../docs/testing.md](../docs/testing.md) 执行后端静态检查与单测（改动解析/检索/生成/Agent/提示词时加跑 `smoke20`）；代码验证完成前冻结文档写入。
