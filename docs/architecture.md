# 系统架构与技术选型

本文档说明 PaperLens 的总体分层架构、模块边界、进程模型与核心技术选型依据。

## 1. 技术栈总览

| 层次 | 选型 | 核心用途 |
|---|---|---|
| 后端框架 | Python 3.12 + FastAPI + Pydantic v2（`uv` 管理依赖） | REST API、SSE 流式问答、强类型请求/响应校验 |
| 数据库与迁移 | SQLAlchemy 2.0 + Alembic（开发态 SQLite WAL / 生产态 PostgreSQL 16） | 用户、论文元数据、分块文本、会话记忆、供应商配置、方法论、Trace 与任务队列 |
| 向量检索 | Qdrant（开发态 `embedded` 本地文件 / 生产态 `server` 容器）+ 自研结构化混合检索流水线 | 稠密向量（`dense`）+ 中文 jieba BM25 稀疏向量（`sparse`）混合检索、RRF 融合与租户过滤 |
| Agent 编排 | LangGraph（严格隔离在 `backend/app/agent/`） | 自适应路由、多子问题拆解、6 个只读学术工具循环、自反思与预算护栏 |
| 多模型调度 | **LiteLLM** | 统一适配 OpenAI / Anthropic / DeepSeek / 智谱 / 通义千问 / Ollama 及自定义兼容接口，支持按次切换模型与思考深度 |
| PDF 解析 | MinerU（本地/云）+ PyMuPDF v3.0（`layout_engine.py`） | 1D 投影分栏、原生书签目录、图注锚定视觉连通分量框图、分栏安全三线表检测与句子级高亮定位 |
| 评测与监控 | 自研评测运行器 + 官方 `ragas`（`langchain-openai`）+ `qa_traces` | 检索/生成/引用/Agent 多层评测、RAGAS 四项指标、瀑布耗时与坏例回流 |
| 前端框架 | React 18 + TypeScript + Vite + Tailwind CSS + TanStack Query + Zustand + KaTeX | 三栏阅读器（版面框叠加 + 一键重解析）、可拖动分栏、多模型对话、方法论管理、双向笔记 + AI 伴读、双 Tab 评测监控台 |

## 2. 逻辑架构与依赖边界

```mermaid
flowchart TB
  subgraph FE[前端 React + TypeScript]
    UI[文献库 / 阅读器 / 跨篇对话 / 方法论 / 笔记 / 评测监控台 / 设置]
  end
  subgraph API[FastAPI API 进程]
    R[api/routers: HTTP + SSE] --> S[services 应用服务层]
  end
  subgraph CORE[领域与能力层]
    D[domain 纯 Pydantic 领域模型]
    P[parsing 解析与后处理]
    IX[indexing 结构切块与索引]
    RT[retrieval 混合检索与重排]
    AG[agent LangGraph 研究引擎]
    AN[answering 上下文管理 / 生成 / 核验]
    EV[evals 离线评测与官方 RAGAS]
  end
  subgraph ADP[adapters 外部适配器]
    MU[MinerU / PyMuPDF]
    VS[Qdrant 向量库封装]
    LLM[LiteLLM / Embedding / Rerank]
    DB[(SQLite / PostgreSQL)]
    FS[(本地文件存储)]
  end
  W[Worker 后台任务线程/进程]

  UI -->|REST / SSE| R
  S --> P & IX & RT & AG & AN & EV
  W --> P & IX & EV
  P --> MU
  IX & RT --> VS
  AG --> RT
  AN & AG & EV --> LLM
  S & W --> DB & FS
  P & IX & RT & AG & AN & EV --> D
```

### 架构依赖铁律（由 `backend/tests/test_architecture_rules.py` 强制校验）
1. `domain/` 为纯 Pydantic 模型层，禁止导入 `fastapi`、`sqlalchemy`、`llama_index`、`langgraph`、`mineru` 或本项目其他层。
2. `api/routers/` 只调用 `services/`，不直接越层调用 `parsing`、`indexing`、`retrieval`、`answering` 或 `adapters`。
3. `llama_index` 仅限 `indexing/`、`retrieval/`、`adapters/`；`langgraph` 仅限 `agent/`，对外统一返回 `domain` 模型，避免上层与特定框架耦合。
4. PDF 解析器仅限 `adapters/parsers/`，`parsing/` 层只面向统一 `ParsedDocument` 抽象工作。
5. 所有向量库查询必须在 `adapters/vectorstore/` 层强制注入 `user_id` 与允许的 `paper_id` 过滤条件，上层无法绕过租户隔离。

## 3. 进程模型与轻量任务队列

- **在线链路**（问答、检索、Trace 查询）：直接在 `api` 进程内异步执行，通过 SSE 推送 `status` → `agent_plan`/`agent_step` → `evidence` → `thinking` → `token` → `citations` → `verification` → `done`。
- **离线链路**（PDF 解析、切片建库、速读卡生成、离线评测）：通过关系库 `jobs` 表驱动轻量任务队列，避免在本地开发态引入 Redis/Celery。
  - **Qdrant 嵌入模式约束**：当 `QDRANT_MODE=embedded` 时，本地 Qdrant 目录存在单进程文件锁，因此开发态默认 `APP_EMBEDDED_WORKER=true`，由 `api` 进程 lifespan 拉起后台 Worker 线程共享同一 Qdrant 实例。
  - **生产部署模式**：当 `QDRANT_MODE=server` 时，设置 `APP_EMBEDDED_WORKER=false`，`api` 与 `worker` 作为独立容器运行。
  - **异常与状态同步**：Worker 执行任务具备心跳续租、超时回收与幂等重试；索引阶段对 `embedding_cache` 按批次去重，异常时自动回滚 DB session 并同步更新 `papers.status='failed'`。
  - **开发态热重载防护**：`start.sh` 中 `uvicorn --reload` 限定 `--reload-dir app`，防止写入 `data/` 或 `evals/reports/` 时触发误重启。

## 4. 多供应商 LLM 调度设计（LiteLLM）

系统通过 `llm_providers` 表与 `backend/app/adapters/llm/client.py` 实现多供应商统一接入：
1. **配置优先级**：优先读取单次对话显式传入的 `(provider_id, model, thinking_level)` → 其次读取会话默认偏好 → 其次读取数据库中标记 `is_default=true` 的启用供应商 → 当 `llm_providers` 表为空时自动回退至 `.env`（`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`）。
2. **思考深度控制与自适应回退**：支持在单次提问时选择思考深度（`off` / `low` / `medium` / `high`），由适配层映射为各供应商兼容的 reasoning 参数，并将返回的推理内容通过 SSE `thinking` 事件推送至前端折叠展示，持久化至 `chat_messages.thinking_text` 与 `qa_traces`；遇到不支持关闭思考的强制推理模型或不支持 `medium` 档位时自动降级重试，避免 400 报错。
3. **自动模型发现与连通性测试**：设置页支持填入 API Key 后自动拉取可用模型列表（`POST /api/llm-providers/discover-models`），并支持针对任意供应商发起实时探活（`POST /api/llm-providers/{id}/test`）。

## 5. 关键数据表与核心 API 摘要

| 类别 | 关键表 | 代表接口 |
|---|---|---|
| 文献与索引 | `papers`、`collections`、`chunks`、`references_`、`embedding_cache`、`paper_cards` | `POST /api/papers`、`GET /api/papers/{id}/parsed`、`POST /api/papers/{id}/reparse`、`GET /api/papers/{id}/card` |
| 对话与记忆 | `chat_sessions`（含 `memory_summary`）、`chat_messages`（含 `thinking_text`）、`qa_traces`、`feedback` | `POST /api/chat/sessions/{id}/messages`（SSE）、`GET/PUT /api/chat/sessions/{id}/memory` |
| 模型与方法论 | `llm_providers`、`methodologies`、`notes` | `GET/POST /api/llm-providers`、`POST /api/llm-providers/discover-models`、`GET/POST /api/methodologies`、`GET/POST /api/notes` |
| 评测与监控 | `eval_runs`、`eval_items`、`jobs` | `POST /api/evals/runs`、`GET /api/admin/traces`、`POST /api/admin/traces/{id}/promote-to-eval` |
