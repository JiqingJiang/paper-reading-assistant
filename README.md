# PaperLens · 学术文献研读助手

> 上传论文 PDF（中英文、单双栏混排、带图表公式），像跟一位读过这些论文的师兄对话一样提问。每一句回答都能**点回原文的具体位置**；多篇论文能一键生成**带出处的对比表**和**综述初稿**；系统自带**评测台**，用数据说明"它到底靠不靠谱"。

本目录当前处于 **Spec 阶段**：只有规格文档，没有代码。后续由 AI 编码助手严格按 `specs/` 实现（SDD，Spec-Driven Development）。

## 这个项目给谁、解决什么

- **使用者**：本科高年级、研究生，以及任何需要大量读论文的人。
- **真实痛点**：
  1. 论文多为双栏，有图表和公式，普通"PDF 聊天"工具解析后语序错乱、表格变成乱码；
  2. AI 回答"看起来对"，但不知道出自哪一页哪一段，不敢写进自己的论文；
  3. 读 10 篇论文后，要手工整理方法、数据集、指标的对比表，非常耗时。
- **项目定位**：在成熟框架（LlamaIndex + LangGraph + MinerU + Qdrant）上做**Agentic 应用**，不重复造 Agent/RAG 轮子；亮点集中在**复杂版式解析、自适应 Agentic 研究引擎（多工具 + 自反思 + 护栏）、句子级可溯源引用核验、多篇对比与综述、五层系统化评测**。

## 文档地图（先读这里）

| 文档 | 内容 |
|---|---|
| [AGENTS.md](AGENTS.md) | **AI 开发者必读**：SDD 流程、门禁、留痕与 Git 规范 |
| [specs/01-product-requirements.md](specs/01-product-requirements.md) | 目标、用户、功能需求（FR 编号）与验收标准 |
| [specs/02-architecture.md](specs/02-architecture.md) | 技术栈、分层、进程模型、目录结构 |
| [specs/03-document-parsing.md](specs/03-document-parsing.md) | PDF 解析（多栏/图表/公式/中英文）与统一文档模型 |
| [specs/04-indexing-and-retrieval.md](specs/04-indexing-and-retrieval.md) | 结构感知切块、混合检索、重排 |
| [specs/05-answering-and-citation.md](specs/05-answering-and-citation.md) | 带引用回答、引用核验、拒答 |
| [specs/06-research-workflows.md](specs/06-research-workflows.md) | 多篇对比表、综述草稿、笔记与导出 |
| [specs/07-data-model-and-api.md](specs/07-data-model-and-api.md) | 数据表与 REST/SSE 接口契约 |
| [specs/08-frontend-ux.md](specs/08-frontend-ux.md) | 页面、交互与视觉规范 |
| [specs/09-evaluation.md](specs/09-evaluation.md) | 评测体系：解析、检索、生成、引用、消融实验 |
| [specs/10-nfr-deployment-security.md](specs/10-nfr-deployment-security.md) | 性能、部署、安全、成本 |
| [specs/11-milestones-and-acceptance.md](specs/11-milestones-and-acceptance.md) | 里程碑、每阶段验收清单与 Git tag |
| [specs/12-agentic-research.md](specs/12-agentic-research.md) | Agentic 研究引擎（LangGraph 自适应路由、6 学术工具、自反思、护栏） |
| [docs/decisions/](docs/decisions/) | 架构决策记录（ADR） |
| [docs/tracks/career-and-research-tracks.md](docs/tracks/career-and-research-tracks.md) | 求职版 / 科研版 / 非计算机专业的包装方式 |
| [docs/devlog/](docs/devlog/) | 开发留痕日志 |

## 如何让 AI 开始开发

把下面这句话发给 AI 编码助手（Antigravity / Claude Code / Codex / Cursor 均可）：

```text
请先完整阅读 AGENTS.md 与 specs/ 全部文档，然后按 specs/11-milestones-and-acceptance.md
从当前未完成的第一个里程碑开始，先给出该里程碑的实现计划给我确认，确认后再开始写代码。
```
