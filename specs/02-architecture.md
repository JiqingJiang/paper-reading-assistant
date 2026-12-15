# 02 · 系统架构（Architecture）

> 状态：v0.2 · 已同步 LiteLLM 多供应商调度、精读方法论、官方 RAGAS 评测与全链路 Trace 监控等迭代改动。

## 1. 技术栈总表

| 层 | 选型 | 说明 |
|---|---|---|
| 后端语言/框架 | Python 3.11+、FastAPI、Pydantic v2 | 依赖管理统一用 **uv**（跨平台、快） |
| RAG 框架 | **LlamaIndex**（core + qdrant 向量库集成 + OpenAI-like LLM/Embedding 集成） | 只用其 Node/Retriever/Postprocessor/LLM 抽象，不 fork（ADR-0002） |
| Agent 编排 | **LangGraph**（状态图 + Checkpoint 人机协同） | 严格隔离在 `app/agent/` 内，负责自适应路由、多工具循环与自反思（ADR-0006） |
| PDF 解析 | **MinerU**（默认 `pipeline` 后端；可选 VLM/hybrid 后端或 MinerU 官方云 API） | 解析器放在适配器接口后面，可替换为 Docling（ADR-0003） |
| PDF 渲染辅助 | PyMuPDF | 页面转图片、页面尺寸、基线文本提取（仅用于评测对照） |
| 向量库 | **Qdrant**：开发态用本地嵌入模式（`path=`，零服务），部署态用 Docker 服务 | 同时存稠密向量与稀疏向量，支持混合检索（ADR-0004） |
| 关系库 | SQLAlchemy 2.0 + Alembic；开发态 **SQLite（WAL）**，部署态 **PostgreSQL 16** | 同一套迁移脚本 |
| 后台任务 | 自研轻量 **DB 任务队列** + 独立 worker 进程 | 不引入 Celery/Redis，降低学生部署门槛（ADR-0005） |
| LLM | **LiteLLM** 统一多供应商路由（支持 OpenAI / Anthropic / DeepSeek / 智谱 / 通义千问 / Ollama / 自定义兼容接口） | 设置页支持多供应商配置，单次对话可动态切换模型与思考深度 |
| Embedding | **BAAI/bge-m3**（多语言，中英跨语言检索；带批次去重缓存与 LRU 查询缓存） | 本地推理或 OpenAI 兼容 API（如 SiliconFlow）二选一 |
| Rerank | **BAAI/bge-reranker-v2-m3**（带重排结果 LRU 缓存） | 本地或 API 二选一 |
| 前端 | React 18 + TypeScript + Vite + Tailwind CSS + Radix UI（shadcn/ui 组件） + TanStack Query + Zustand | |
| PDF 阅读器 | pdf.js（`react-pdf` 封装）+ 自绘高亮叠加层 + 引用图表内嵌预览 | |
| 富文本渲染 | react-markdown + KaTeX（公式）+ 表格组件 | |
| 文档导出 | python-docx（Word）、自研参考文献格式化（GB/T 7714 / APA） | |
| 评测 | 自研评测运行器 + 官方 **ragas**（Faithfulness / Relevancy / Context Precision & Recall）+ 开源 `arxiv_bench30` 基准 | 见 09 |
| 可观测性 | 结构化日志（structlog）+ 全链路 Trace（各阶段瀑布耗时、四路召回分、思考轨迹、一键转坏例） | 见 05 / 09 |
| 部署 | Docker Compose：nginx + api + worker + postgres + qdrant | 见 10 |

## 2. 逻辑架构与分层

```mermaid
flowchart TB
  subgraph FE[前端 React]
    UI[文献库/阅读器/问答/对比表/综述/评测台]
  end
  subgraph API[api 进程 FastAPI]
    R[routers: HTTP + SSE] --> S[services 应用服务]
  end
  subgraph CORE[领域与能力层]
    D[domain 领域模型<br/>纯 Pydantic，无外部依赖]
    P[parsing 解析]
    IX[indexing 切块与索引]
    RT[retrieval 检索]
    AN[answering 生成与核验]
    WF[workflows 对比表/综述]
    EV[evals 评测]
  end
  subgraph ADP[adapters 外部适配器]
    MU[MinerU / Docling]
    LI[LlamaIndex + Qdrant]
    LLM[LLM / Embedding / Rerank 客户端]
    DB[(SQL DB)]
    FS[(文件存储)]
  end
  W[worker 进程<br/>解析/索引/评测任务]
  UI -->|REST/SSE| R
  S --> P & IX & RT & AN & WF & EV
  W --> P & IX & EV
  P --> MU
  IX & RT --> LI
  AN & WF & EV --> LLM
  S & W --> DB & FS
  P & IX & RT & AN & WF & EV --> D
```

### 依赖方向铁律（由 `tests/test_architecture_rules.py` 机械检查）
1. `domain` 不得导入任何本项目其他包，也不得导入 `fastapi`、`sqlalchemy`、`llama_index`、`mineru`。
2. `api/routers` 只能调用 `services`，不得直接调用 `parsing/indexing/retrieval/answering/adapters`。
3. **LlamaIndex 与 LangGraph 类型不得越过边界**：LlamaIndex 仅限 `indexing`、`retrieval`、`adapters`，LangGraph 仅限 `agent/`；对外一律返回 `domain` 模型（如 `RetrievedChunk`、`AgentStep`），保证将来可换框架。
4. **MinerU 只允许出现在 `adapters/parsers/` 中**；`parsing` 层只认识统一文档模型 `ParsedDocument`。
5. `workers` 与 `api/routers` 互不导入，二者都只依赖 `services`（仅允许 `app/main.py` 在 `APP_EMBEDDED_WORKER=true` 时挂载 worker 生命周期钩子）。

## 3. 进程模型

| 进程 | 职责 | 开发态启动 | 部署态 |
|---|---|---|---|
| `api` | HTTP/SSE 接口、鉴权、问答（在线链路） | `uv run uvicorn app.main:app --reload --reload-dir app`（限定监听 `app/` 避免数据写入误重启） | gunicorn + uvicorn workers（2–4 个） |
| `worker` | 消费任务：解析、索引、速读卡生成、评测运行 | 默认 `APP_EMBEDDED_WORKER=true`（见下注）；独立进程：`uv run python -m app.workers.main` | 1 个容器；解析并发数可配置（默认 1，GPU 时可 2） |
| `frontend` | 页面 | `npm run dev`（Vite 代理 `/api`） | 构建为静态文件，由 nginx 托管 |
| `qdrant` | 向量库 | 嵌入模式（无需进程） | 容器 |
| `postgres` | 关系库 | 不需要（SQLite） | 容器 |

> **Qdrant 嵌入模式单进程约束（重要）**：Qdrant 本地文件模式（`QDRANT_MODE=embedded`）对数据目录加文件锁，**不允许两个独立 OS 进程同时打开同一目录**。因此：
> - 开发态默认设置 `QDRANT_MODE=embedded` + `APP_EMBEDDED_WORKER=true`：由 `api` 进程在启动 lifespan 时拉起后台 worker 线程，共享同一 `QdrantClient` 实例（无需 Docker 即可一键运行）；
> - 当切换到 `QDRANT_MODE=server`（本地 Docker Qdrant 或生产部署）时，设置 `APP_EMBEDDED_WORKER=false`，`api` 与 `worker` 作为独立容器/进程运行。

在线问答链路**不经过队列**（直接在 api 进程内异步执行并 SSE 流式返回）；所有耗时 > 5 秒的离线任务都经过队列。

## 4. 源码目录结构（实现时必须遵守）

```text
04-paper-reading-assistant/
├── AGENTS.md
├── README.md
├── specs/                      # 规格（单一事实源，与当前代码实现保持同步）
├── backend/
│   ├── pyproject.toml
│   ├── alembic/
│   ├── app/
│   │   ├── main.py             # FastAPI 入口
│   │   ├── config.py           # pydantic-settings，读取 .env
│   │   ├── domain/             # 领域模型：ParsedDocument, Block, Chunk, Citation, LlmProvider, Methodology...
│   │   ├── db/                 # ORM 模型、session、repository
│   │   ├── api/routers/        # auth, papers, collections, chat, llm_providers, methodologies, workflows, notes, admin_evals
│   │   ├── services/           # 应用服务（含 llm_provider_service, methodology_service, chat_service, admin_service）
│   │   ├── parsing/            # 解析编排、后处理（阅读顺序修正、跨页合并、元数据抽取）
│   │   ├── indexing/           # 结构化切块（含参考文献分块）、批量索引写入
│   │   ├── retrieval/          # 合并查询改写与跨语种扩展、并发混合检索、缓存重排、批量邻接扩展
│   │   ├── agent/              # LangGraph 状态图、多片段意图路由与子问题拆解、6 个学术工具、自反思与护栏
│   │   ├── answering/          # 上下文窗口与会话记忆管理、带引用生成、引用解析、核验、拒答
│   │   ├── workflows/          # 速读卡、对比表、综述、导出、参考文献格式化
│   │   ├── evals/              # 评测数据加载、运行器、官方 ragas 适配（ragas_eval.py）、指标与报告
│   │   ├── adapters/
│   │   │   ├── parsers/        # mineru_local.py, mineru_cloud.py, pymupdf_baseline.py, docling.py
│   │   │   ├── llm/            # LiteLLM 多供应商客户端封装、思考深度控制、token 计量
│   │   │   ├── embedding/      # 本地 / API + 中英学术同义词扩展
│   │   │   ├── rerank/         # 本地 / API
│   │   │   ├── vectorstore/    # Qdrant 封装（LlamaIndex QdrantVectorStore）
│   │   │   └── storage/        # 本地文件存储（预留 S3 接口）
│   │   ├── workers/            # 任务队列与 worker 主循环（含失败状态同步与异常回滚）
│   │   └── prompts/            # 所有提示词模板（.md / .jinja），禁止散落在代码里
│   └── tests/
│       ├── unit/
│       ├── integration/
│       ├── fixtures/pdfs/      # 小型、可公开再分发的测试 PDF（见 10 文档版权说明）
│       └── test_architecture_rules.py
├── frontend/
│   ├── package.json
│   └── src/
│       ├── app/                # 路由与布局
│       ├── pages/              # Library, Collection, Reader, Chat, Methodologies, Notes, Evals, Settings, Login
│       ├── components/         # PdfPageCanvas, ModelSelector, CitationMediaStrip, MethodologyBar, PaperNotesPanel, SessionMemoryModal...
│       ├── api/                # 类型安全的请求封装（由 OpenAPI 生成类型）
│       ├── stores/
│       └── styles/             # 设计令牌（tokens.css）
├── evals/
│   ├── datasets/               # 评测集（JSONL）；大文件用下载脚本获取，不入库
│   ├── configs/                # 评测配置 YAML
│   └── reports/                # 评测报告（Markdown + JSON，入库，作为留痕）
├── scripts/
│   ├── start.sh / start.ps1 / start.bat   # 一键启动（开发态）
│   ├── preflight.py            # 环境预检
│   ├── download_models.py      # 下载 MinerU / bge 模型（支持 ModelScope 国内源）
│   └── download_demo_papers.py # 下载演示论文（开放许可）
├── deploy/
│   ├── docker-compose.yml
│   ├── docker-compose.gpu.yml  # GPU 覆盖文件
│   ├── nginx.conf
│   └── Dockerfile.api / Dockerfile.worker / Dockerfile.frontend
└── .env.example
```

## 5. 配置（`.env.example` 必含项）

```dotenv
APP_ENV=dev                         # dev | prod
SECRET_KEY=change-me
DATABASE_URL=sqlite:///./data/app.db  # prod: postgresql+psycopg://...
DATA_DIR=./data                     # PDF、页面图片、解析产物
QDRANT_MODE=embedded                # embedded | server
QDRANT_PATH=./data/qdrant
QDRANT_URL=http://qdrant:6333

PARSER_DEFAULT=mineru_local         # mineru_local | mineru_cloud | docling
MINERU_BACKEND=pipeline             # pipeline | vlm-* | hybrid-*（需 GPU）
MINERU_MODEL_SOURCE=modelscope      # huggingface | modelscope
MINERU_CLOUD_TOKEN=
PARSE_CONCURRENCY=1

LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=
LLM_MODEL=deepseek-chat
LLM_JUDGE_MODEL=                    # 评测裁判模型，建议与生成模型不同
VLM_MODEL=                          # 可选：图片描述用的视觉模型

EMBEDDING_PROVIDER=api              # api | local
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_API_KEY=
EMBEDDING_MODEL=BAAI/bge-m3
RERANK_PROVIDER=api                 # api | local | none
RERANK_MODEL=BAAI/bge-reranker-v2-m3

REGISTRATION_MODE=open              # open | invite | closed
```

> 注意：上面的模型名与服务商只是默认值。实现时必须以各服务商**当期官方文档**为准，模型名全部写在配置里，代码中不得硬编码。

## 6. 关键时序：一次问答

```mermaid
sequenceDiagram
  participant U as 前端
  participant A as api /chat
  participant RT as retrieval
  participant AN as answering
  U->>A: POST /chat/sessions/{id}/messages (SSE)
  A->>RT: 查询改写(结合历史) → 子查询列表
  RT->>RT: 稠密+稀疏检索(限定 paper_ids) → RRF 融合 → Rerank → 邻接扩展
  RT-->>A: RetrievedChunk[] (含 page/bbox)
  A->>AN: 证据编号 [1..n] + 问题
  AN-->>U: event: token（流式正文，含 [n]）
  AN->>AN: 解析句子与引用 → 引用核验(批量)
  AN-->>U: event: citations（引用详情+坐标）
  AN-->>U: event: verification（逐句支持度）
  AN-->>U: event: done（trace_id, 用量）
```
