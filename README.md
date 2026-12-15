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

**PaperLens** 是一款聚焦**“可核验学术精读”**的全栈 AI 论文工作台——核心原则不是堆功能，而是让**每一条模型结论都能被快速验伪、可度量、可回归**。上传复杂学术 PDF（或免配置 Key 一键加载内置样例论文），每条回答均附带带核验状态的 span 级引用角标（`✓ 支持` / `~ 部分支持` / `! 未支持` / `? 未定位`），点击即可 350ms 荧光笔回跳原文精确位置，并支持一键标错进入持续优化的数据飞轮。

## 界面预览

<p align="center">
  <img src="docs/assets/workspace-preview.svg" alt="PaperLens 三栏学术阅读器与可溯源问答" width="100%" />
</p>

## 核心能力

- **3 分钟首次闭环（零 Key 可体验）**：空文库首屏内置 CC0 样例论文，一键加载即可直接体验「提问 → 带核验状态角标 → 原文高亮回跳 → 存为笔记」完整闭环；侧边栏清晰区分**核心精读**与**进阶工作流**（多篇对比、综述草稿、精读方法论）。
- **Span 级引用核验与一键标错**：独立引用核验步骤输出每个角标的核验状态、置信度、对齐原文句段（`aligned_quote`）、匹配级别与失败原因；支持针对单条引用一键「标错」，自动沉淀至坏例回归集。
- **复杂 PDF 解析（v3.0）与版面回归套件**：内置第一性原理版面引擎并兼容 MinerU，提供统一 `DocumentParser` 接口与 5 类经典学术版面回归门禁（双栏顺序、三线表、图注绑定、公式保留、页眉页脚去噪），避免改一处坏一片。
- **Agent 预算护栏与可解释轨迹**：自适应在 Fast RAG 与 6 工具 Agentic 模式间路由，默认展示简化轨迹卡片（触发原因、步数/上限、Token 消耗、耗时、终止原因与每步状态）。
- **无打扰数据飞轮与可核验评测**：通过隐私白名单静默采集引用点击、存笔记、角标定位失败等隐式信号，自动聚类高优先级坏例并支持一键导出回归集；评测体系拆分**答案正确性（Answer F1）**与**引用支持度 / 精确率 / 召回率 / 定位率**，防止“答对了但引用错”。
- **安全与本地优先**：API Key 静态 Fernet 加密存储、出站 URL SSRF 防护、日志自动脱敏、用户会话严格隔离与删除即真删。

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

启动后访问 **http://localhost:5173**（首个注册账号自动成为管理员）。未填 `LLM_API_KEY` 也可直接点击首页 **「体验样例论文」** 走通离线演示闭环；启动后可在 **设置（`/settings`）** 在线添加多家大模型供应商（密钥自动加密保存）。

> 生产环境 Docker Compose 部署与组件依赖（API / Worker / Qdrant / Postgres）见 [deploy/README.md](deploy/README.md)。

## 文档

- [系统架构与技术选型](docs/architecture.md) — 分层架构图、模块边界、LiteLLM 调度与轻量队列设计
- [解析、检索与 Agent 引擎](docs/rag-and-agent.md) — PDF 后处理、混合检索优化、6 个只读学术工具与引用核验
- [评测体系、数据飞轮与全链路监控](docs/evaluation-and-observability.md) — `arxiv_bench30` 指标、版面回归集、引用可核验指标与无打扰数据飞轮
- [安全、隐私与部署边界](docs/security-and-privacy.md) — API Key 加密、SSRF 防护、遥测隐私白名单与本地/云版边界
- [开发、测试与部署指南](docs/development-and-deployment.md) — 环境变量、测试评测命令、Docker 部署与排障
- [开源贡献指南（CONTRIBUTING.md）](CONTRIBUTING.md) — 如何提交坏 PDF 版面样例、引用错误样例与插件扩展
- [AI 研发规范（AGENTS.md）](AGENTS.md) — SDD 规范、工程红线与双分支 Git 约定

## 开发分支与许可

- **分支约定**：日常开发统一在 `develop` 分支进行，`main` 仅保留稳定发布版本。
- **隐私与许可**：用户上传的论文、本地数据库、遥测事件与加密密钥均默认留在本地；本项目集成 MinerU 与 PyMuPDF（AGPL-3.0 兼容许可），内置样例论文与测试夹具 PDF 为 CC0 1.0 原创生成。
