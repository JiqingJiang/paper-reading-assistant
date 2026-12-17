# PaperLens 技术文档中心

PaperLens 是一款面向学术论文精读、可溯源问答与检索评测的全栈 AI 应用，基于 **FastAPI + SQLAlchemy + Qdrant + LangGraph + LiteLLM + 官方 RAGAS** 与 **React + TypeScript + Vite + Tailwind CSS** 构建，支持本地零 Docker 一键运行与 Docker Compose 生产部署。

## 文档导航

| 文档 | 内容说明 |
|---|---|
| [系统架构与技术选型](architecture.md) | 前后端分层、目录职责、依赖边界铁律、SSE 问答时序、LiteLLM 多供应商接入、Qdrant 双模式与轻量 DB 队列设计 |
| [解析、检索与 Agent 引擎](rag-and-agent.md) | 复杂 PDF 解析与参考文献分块入库、混合检索（Dense + BM25 + RRF + Rerank）与性能优化、LangGraph 多步路由与 6 个只读学术工具、上下文记忆与方法论注入、引用核验与荧光笔高亮 |
| [评测体系与全链路可观测监控](evaluation-and-observability.md) | `arxiv_bench30` 开源 3 篇论文 30 题六分类基准、官方 `ragas` 四项端到端指标、定向优化前后实测对比、全链路瀑布耗时 Trace 与一键坏例回流 |
| [本地开发、测试与部署指南](development-and-deployment.md) | 环境预检、`.env` 与多供应商配置、一键启动脚本、前后端自动化测试命令、Docker Compose 生产部署与常见问题排查 |
| [工程决策与问题复盘](decisions/README.md) | 真实使用中暴露的典型问题现象、深度根因分析、架构决策与修复范围沉淀 |

## 核心能力速览

- **复杂版面解析与三栏阅读器**：支持 MinerU / PyMuPDF 双后端解析，抽取正文、表格、图表、公式与参考文献；前端提供 PDF 原文、版面框叠加层、结构化解析、速读卡与双向笔记联动。
- **结构化混合检索与精准溯源**：按章节、图表、公式与参考文献分块，结合 Qdrant 稠密检索 + 中文 jieba BM25 稀疏检索 + RRF 融合 + 重排 + 批量邻接扩展；每条结论附带可点击引文角标与图表缩略条，点击直接回跳 PDF 原文并高亮定位。
- **多步 Agent 引擎与多模型按次切换**：基于 LangGraph 按意图自动在 Fast RAG 与 Agentic Research 间路由，内置 6 个只读受控学术工具；基于 LiteLLM 支持配置多家大模型供应商，并可在每次对话时动态选择模型与思考深度。
- **精读方法论与会话记忆**：支持内置及自定义论文精读模板（提问框 `@` 快捷注入），由上下文管理器按 token 预算维护多轮历史与会话长期记忆摘要。
- **离线评测与全链路 Trace 监控**：内置开源 `arxiv_bench30` 评测集与官方 `ragas` 评测模块，提供双 Tab 监控台查看各阶段毫秒耗时、四路召回分、思考轨迹，并支持一键将坏例沉淀回回归集。

## 相关参考
- 规格单一事实源：`../specs/01` ～ `../specs/12`
- 顶层研发规范：`../AGENTS.md`
- 生产部署说明：`../deploy/README.md`
