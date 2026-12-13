# PaperLens · 学术文献研读助手

> 上传论文 PDF（中英文、单双栏混排、带图表公式），像跟一位读过这些论文的师兄对话一样提问。每一句回答都能**点回原文的具体位置**；多篇论文能一键生成**带出处的对比表**和**综述初稿**；系统自带**五层评测台**，用数据说明"它到底靠不靠谱"。

本项目已按 **SDD（Spec-Driven Development）** 完成全部 **M0–M6** 里程碑研发，支持 **macOS / Windows / Linux 零 Docker 一键本地运行** 与 **Docker Compose 单机生产部署**。

## 核心特性

1. **复杂学术 PDF 解析与可视化（M2）**：MinerU（本地/云）+ PyMuPDF 结构化/基线适配器、P1–P14 后处理流水线（页眉页脚剔除、分带阅读顺序修复、连字符与跨页合并、章节树、合并单元格网格展开、双语元数据、质量自检）、前端三栏阅读器与 PDF 原文精确对齐的"版面框"叠加层。
2. **结构感知混合检索与句子级可溯源问答（M3）**：结构感知切块 + 上下文标题、Qdrant 混合检索（Dense + 中文 jieba BM25 Sparse + RRF + Rerank + 强制 `user_id` 租户隔离）、PyMuPDF 句子级精确高亮定位（350ms 荧光笔动效）、批量引用核验（`supported/partial/unsupported` + 严格模式）与三种拒答触发。
3. **LangGraph Agentic 研究引擎与工作流（M4）**：自适应路由（Fast RAG vs Agentic Loop）、6 个只读受控学术工具（含 AST 白名单安全数学计算器 `python_calc` 与表格数值工具 `table_query`）、自反思与预算护栏；单篇速读卡、多篇对比表（MD/CSV/Excel 导出）、综述草稿（提纲确认 + GB/T 7714-2015 / APA 7 + Word `.docx` 导出 + 合规提示）、研究笔记与 arXiv/DOI 导入。
4. **五层评测体系与管理后台（M5）**：CLI 评测运行器（`smoke20 --gate` 回归门禁 + 消融实验矩阵 + 95% Bootstrap CI + 配对检验 + Cohen's κ）、网页评测台（`/admin/evals`）与管理员模型配置/邀请码后台（`/settings`）。

## 快速启动（本地开发态，无需 Docker）

### macOS / Linux
```bash
bash scripts/start.sh
```

### Windows 10 / 11
双击 `scripts\start.bat`，或在 PowerShell 中运行：
```powershell
.\scripts\start.ps1
```

启动后访问：**http://localhost:5173**（首个注册用户自动成为管理员；不填写 `LLM_API_KEY` 也可在离线演示模式下完整体验上传、解析、检索、带引用问答与工作流）。

## 生产部署（Docker Compose）
详见 [deploy/README.md](deploy/README.md)。

## 常用测试与评测命令

```bash
# 后端测试（含 5 条架构依赖门禁、安全硬化、集成与单元测试）
cd backend && uv run pytest -v

# 运行 smoke20 回归评测门禁
cd backend && uv run python -m app.evals.run --dataset smoke20 --config evals/configs/default.yaml --gate

# 运行消融实验矩阵
cd backend && uv run python -m app.evals.ablation --spec evals/configs/ablation_matrix.yaml

# 前端 lint、类型检查、单测与构建
cd frontend && npm run lint && npm run typecheck && npm run test && npm run build
```

## 许可说明
本项目集成了 MinerU 与 PyMuPDF（AGPL-3.0 兼容许可），测试夹具 PDF 均采用 CC0 1.0 原创生成（见 `backend/tests/fixtures/pdfs/LICENSES.md`）。

## 规格与留痕文档
- 顶层研发宪法：[AGENTS.md](AGENTS.md)
- 全部规格文档：`specs/01` ～ `specs/12`
- 架构决策记录：`docs/decisions/ADR-0001` ～ `ADR-0006`
- 里程碑研发日志：`docs/devlog/2026-12-13-m0` ～ `m6`
