# 2026-12-13 · M4：Agentic 研究引擎、跨篇问答与研究工作流

## 1. 目标与范围
完成 `specs/11-milestones-and-acceptance.md` 定义的 **M4**（FR-03 P1, 11, 15, 17, 18, 20, 21, 22, 23, 33）：基于 LangGraph 的自适应研究引擎（6 个只读学术工具 + 自反思 + 预算护栏 + 时间线 SSE）、跨篇问答、速读卡、多篇对比表（含 MD/CSV/XLSX 导出）、综述草稿（提纲确认 + GB/T 7714 & APA 7 + Word/MD 导出 + 合规提示）、研究笔记、选中即问与 arXiv/DOI 导入。

## 2. 实际完成项
- **LangGraph Agentic 引擎（严格隔离在 `app/agent/`）**：
  - `tools.py`：实现 `search_papers / read_section / table_query / python_calc / inspect_figure / lookup_external_ref` 6 个学术只读工具；`safe_python_calc` 采用严格 AST 白名单拦截任意注入；全部本地工具强制校验 `allowed_paper_ids` 租户隔离。
  - `graph.py`：LangGraph `StateGraph` 编排自适应路由（`fast_rag` vs `agentic`）、子问题拆解、自反思与连续空步/步数/Token/超时护栏；SSE 推送 `agent_plan` 与 `agent_step` 并写入 `chat_messages.agent_steps` 与 `qa_traces`。
- **研究工作流（`app/workflows/` & `app/services/workflow_service.py`）**：
  - `citation_style/formatter.py`：GB/T 7714-2015 与 APA 7 格式化器（覆盖中英文 1/2/≥3 作者、期刊/会议/预印本）。
  - `exporters.py`：对比表 MD/CSV/XLSX 导出；综述草稿 Word(`.docx`)/MD 导出（默认附合规提示）。
  - 速读卡（未提及局限输出"论文未明确说明"）、笔记 CRUD+导出、选中即问 `/chat/quick`、arXiv/DOI 导入 `/papers/import`。
- **前端 M4 页面**：`ChatPage.tsx`、`ComparePage.tsx`、`ReviewPage.tsx`、`NotesPage.tsx`、`PaperCardPanel.tsx`。

## 3. 实测验证结果
- `uv run pytest -v`：`29 passed, 1 skipped (PG), 0 failed`（含 AST 沙箱安全测试、12+ 条 GB/T & APA 格式化单测、Agentic SSE 路由与全部工作流/导出集成测试、架构规则测试确认 LangGraph 未越界）。
- `uv run ruff check .` & `uv run mypy app/domain app/services`：0 errors。
- `npm run lint && npm run typecheck && npm run test && npm run build`：全部通过。
