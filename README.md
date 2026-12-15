<p align="center">
  <img src="docs/assets/hero-banner.svg" alt="PaperLens — 学术文献研读助手" width="100%" />
</p>

<p align="center">
  <a href="#界面预览">界面预览</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#实测效果">实测效果</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#文档">文档</a>
</p>

**PaperLens** 是一款面向学术论文精读、句子级可溯源问答与检索评测的全栈 AI 工作台。上传复杂学术 PDF 后，每条回答都附带可点击的引文角标与核验状态，一键回跳原文精确位置并高亮；内置多模型热切换、LangGraph 研究引擎与官方 RAGAS 评测闭环。

## 界面预览

<p align="center">
  <img src="docs/assets/workspace-preview.svg" alt="PaperLens 三栏学术阅读器与可溯源问答" width="100%" />
</p>

## 核心能力

- **复杂 PDF 解析（v3.0）与三栏阅读器**：内置第一性原理版面引擎（1D 投影分栏、原生书签目录、图注锚定视觉连通分量框图、分栏安全三线表检测）并兼容 MinerU；支持版面框叠加、一键重解析、速读卡、可拖动分栏及笔记区 **AI 实时伴读对话**。
- **结构感知混合检索与句子级溯源**：Qdrant 稠密检索 + 中文 jieba BM25 + RRF + 重排，支持 `[n]` 角标引用核验、图表缩略条与 350ms 荧光笔原文定位。
- **LangGraph 多步研究与多模型切换**：自适应在 Fast RAG 与 6 工具 Agentic 模式间路由；基于 LiteLLM 统一接入主流大模型，支持填入 API Key **自动拉取可用模型列表**、按次切换模型与思考深度（兼容强制思考模型自动回退）。
- **精读方法论与学术工作流**：支持 `@` 快捷注入精读模板、会话长期记忆、多篇对比表（MD/CSV/Excel）与综述草稿（`.docx` + GB/T 7714 / APA 7）。
- **RAGAS 评测与全链路 Trace 监控**：内置公开 `arxiv_bench30` 基准、官方 `ragas` 指标与毫秒级耗时瀑布监控台（`/admin/evals`）。

## 实测效果

在公开基准 **`arxiv_bench30`**（*Attention* / *RAG* / *LoRA*，30 题六分类）上，经参考文献分块、多片段路由拆解与中英学术同义词优化后，**Recall@8 由 78.2% 提升至 91.0%（+12.8 pp）**，多片段综合题提升 **+44.4 pp**：

<p align="center">
  <img src="docs/assets/arxiv-bench30-chart.svg" alt="arxiv_bench30 离线评测对比" width="100%" />
</p>

## 快速开始

前置环境：**Python 3.11 / 3.12 (`uv`)**、**Node.js 20+**。本地默认使用 SQLite + Qdrant 嵌入模式，**无需 Docker** 即可一键启动：

```bash
git clone https://github.com/<your-username>/paper-reading-assistant.git
cd paper-reading-assistant
cp .env.example .env

# macOS / Linux（Windows 可双击 scripts\start.bat 或运行 .\scripts\start.ps1）
bash scripts/start.sh
```

启动后访问 **http://localhost:5173**（首个注册账号自动成为管理员）。未填 `LLM_API_KEY` 也可在离线演示模式下完整体验；启动后可在 **设置（`/settings`）** 在线添加多家大模型供应商。

> 生产环境 Docker Compose 部署见 [deploy/README.md](deploy/README.md)。

## 文档

- [系统架构与技术选型](docs/architecture.md) — 分层架构图、模块边界、LiteLLM 调度与轻量队列设计
- [解析、检索与 Agent 引擎](docs/rag-and-agent.md) — PDF 后处理、混合检索优化、6 个只读学术工具与引用核验
- [评测体系与全链路监控](docs/evaluation-and-observability.md) — `arxiv_bench30` 详细指标、官方 RAGAS 与 Trace 排查
- [开发、测试与部署指南](docs/development-and-deployment.md) — 环境变量、测试评测命令、Docker 部署与排障
- [AI 研发规范（AGENTS.md）](AGENTS.md) — SDD 规范、工程红线与双分支 Git 约定

## 开发分支与许可

- **分支约定**：日常开发统一在 `develop` 分支进行，`main` 分支仅保留稳定发布版本。
- **隐私与许可**：用户上传的论文、本地数据库与密钥均默认 `.gitignore` 留在本地；本项目集成 MinerU 与 PyMuPDF（AGPL-3.0 兼容许可），测试夹具 PDF 为 CC0 1.0 原创生成。
