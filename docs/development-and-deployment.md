# 本地开发、测试与部署指南

本文档提供 PaperLens 的环境准备、配置说明、本地开发启动、自动化测试验证与 Docker Compose 生产部署指引。

## 1. 环境要求

- **Python**：3.11+（推荐 3.12），包管理工具 `uv`
- **Node.js**：20+ 与 `npm`
- **本地零 Docker 模式**：无需安装 PostgreSQL、Qdrant 或 Redis，开箱即用 SQLite（WAL）+ Qdrant 本地嵌入模式 + 内嵌 Worker 线程
- **生产部署模式**：Docker + Docker Compose（可选 NVIDIA GPU 支持）

## 2. 环境变量与多供应商配置

首次运行前复制 `.env.example` 为 `.env`：

```dotenv
APP_ENV=dev
SECRET_KEY=change-me
DATABASE_URL=sqlite:///./data/app.db
DATA_DIR=./data
QDRANT_MODE=embedded
QDRANT_PATH=./data/qdrant
APP_EMBEDDED_WORKER=true

# 默认 LLM 兜底配置（当设置页尚未添加供应商时生效）
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=
LLM_MODEL=deepseek-chat

# Embedding 与 Rerank（支持 api 或 local）
EMBEDDING_PROVIDER=api
EMBEDDING_MODEL=BAAI/bge-m3
RERANK_PROVIDER=api
RERANK_MODEL=BAAI/bge-reranker-v2-m3
```

> **多供应商热切换**：启动后进入前端 **设置（`/settings`）** 页面，可直接新增/编辑多家大模型供应商（OpenAI、Anthropic、DeepSeek、智谱、通义千问、Ollama 等），填入 API Key 后自动拉取可用模型列表并支持“测试连接”；之后在任意对话输入框左下角按次切换模型与思考深度，无需重启后端。

## 3. 一键启动（本地开发态）

### macOS / Linux
```bash
bash scripts/start.sh
```

### Windows 10 / 11
双击 `scripts\start.bat`，或在 PowerShell 执行：
```powershell
.\scripts\start.ps1
```

- 环境预检脚本：`uv run python scripts/preflight.py`
- 启动后访问前端：**http://localhost:5173**，后端 OpenAPI 文档：**http://localhost:8000/docs**。
- 首个注册账号自动获得管理员权限；未配置 `LLM_API_KEY` 时也可在离线演示模式下完整体验上传解析、混合检索与评测台。

### 手动分终端调试
```bash
# 终端 1：启动后端 API（限定 --reload-dir app 避免数据写入误重启）
cd backend && uv run uvicorn app.main:app --reload --reload-dir app --port 8000

# 终端 2：启动前端 Vite 开发服务
cd frontend && npm run dev
```

## 4. 代码质量检查与自动化测试

### 后端检查（Lint + 单元与集成测试）
```bash
cd backend
uv run ruff check app tests
LLM_API_KEY="" uv run pytest -q
```
测试覆盖架构依赖边界（`test_architecture_rules.py`）、结构切块与参考文献索引、Qdrant 租户隔离、LiteLLM 多供应商调度、上下文窗口管理、精读方法论、Agent 工具安全护栏与 API 鉴权。

### 前端检查（TypeScript 类型 + ESLint + 单测 + 构建）
```bash
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

## 5. 生产部署（Docker Compose）

生产环境使用 `deploy/docker-compose.yml` 编排 `nginx + api + worker + postgres + qdrant`（GPU 解析可叠加 `deploy/docker-compose.gpu.yml`）：

```bash
cd deploy
docker compose up -d --build
```

关键生产注意事项：
1. 将 `.env` 中 `QDRANT_MODE=server`、`APP_EMBEDDED_WORKER=false`，由独立 `worker` 容器消费任务队列。
2. 修改 `SECRET_KEY` 为高强度随机串，按需设置 `REGISTRATION_MODE=invite` 或 `closed`。
3. 定期使用 `scripts/backup.sh` 备份关系库与 `data/` 文件存储目录；可用 `scripts/loadtest.py` 做基础并发压测。
4. **单容器在线演示沙盒**（Hugging Face Spaces / ModelScope Studio）：根目录 `Dockerfile` 与 `deploy/hf-entrypoint.sh` 支持前后端合包单容器运行（默认 `PORT=7860`、`SANDBOX_MODE=true`，自动执行单用户上传篇数上限与到期清理），可通过 `scripts/deploy_hf_space.sh` 一键推送。

## 6. 常见问题排查

- **启动提示 Qdrant 目录被锁**：确认 `QDRANT_MODE=embedded` 时没有同时启动两个独立进程（例如不要同时手动起 `app.workers.main` 与 `APP_EMBEDDED_WORKER=true` 的 `api`）。
- **上传 PDF 后状态一直停留在 `parsing`**：检查 `api` 进程日志中是否因网络受限导致首次下载 MinerU 模型失败，可在 `.env` 中设置 `MINERU_MODEL_SOURCE=modelscope` 或临时切换 PyMuPDF 解析档位。
- **后端改代码后不热重载或频繁重启**：确保启动参数包含 `--reload-dir app`，避免监听根目录下的 `data/` 与 `evals/reports/`。
