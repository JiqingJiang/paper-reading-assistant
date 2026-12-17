# PaperLens 项目文档与活规格中心（SDD Living Specs）

PaperLens 是基于 **FastAPI + SQLAlchemy + Qdrant + LangGraph + LiteLLM + 官方 RAGAS** 与 **React + TypeScript + Vite + Tailwind CSS** 构建的学术文献研读助手。

本项目**全程采用 SDD（规范驱动开发）**：本目录（`docs/`）是唯一现行有效的项目规格与技术文档中心，供开发者与 AI Agent 按需定点读取。

## 核心规格与文档导航

| 文档 | 内容说明 |
|---|---|
| [系统架构与代码地图](architecture.md) | 技术栈、分层依赖铁律、前后端核心代码目录地图、SSE 契约、多供应商调度与 API 摘要 |
| [核心研发规范（Core Guidelines）](core-guidelines/README.md) | 编号硬性研发规则（`CG-G*` / `CG-B*` / `CG-F*` / `CG-P*`），供编码与 `/review` 直接引用 |
| [防御性工程模式（Defensive Patterns）](defensive-patterns/README.md) | 并发缓存、跨语言检索拒答、块级核验、流式引用渲染等易复发暗坑与防护模式 |
| [解析、检索与 Agent 引擎](rag-and-agent.md) | PDF 解析、结构感知切块、混合检索、LangGraph 多步路由、6 个受控工具与引用核验规格 |
| [评测体系与可观测监控](evaluation-and-observability.md) | `smoke20` / `arxiv_bench30`、RAGAS 指标、版面回归、Trace 耗时瀑布与数据飞轮 |
| [安全与隐私设计](security-and-privacy.md) | 多租户隔离、密钥加密、SSRF 防护与零 PII 数据飞轮边界 |
| [测试与验证策略](testing.md) | 测试分层、按改动面最小精准选跑规则与测试隔离要求 |
| [本地开发与生产部署](development-and-deployment.md) | 环境预检、`.env` 配置、一键启动与 Docker Compose 部署指南 |

## 关联入口
- 上下文加载路由总入口：[../AGENTS.md](../AGENTS.md)（`CLAUDE.md` 软链接至此）
- 开发过程经验与决策记录：[../.agents/notes/README.md](../.agents/notes/README.md)（收口后按需沉淀）
- 生产部署配置说明：[../deploy/README.md](../deploy/README.md)
