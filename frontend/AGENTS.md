# AGENTS.md — Frontend 上下文加载路由

修改 `frontend/` 前，按下方路由**只读与本次任务相关的规格文档**，不在本文件重复抄写组件细节，也不全量扫描 `frontend/src/`。

## 1. 基础必读（每次改前端必看）

- 前端与通用编号红线：[frontend.md](../docs/core-guidelines/frontend.md)（`CG-F1`～`CG-F3`）、[general.md](../docs/core-guidelines/general.md)（`CG-G3`～`CG-G5`）
- 页面与组件目录地图：[architecture.md](../docs/architecture.md)（§2.2 前端代码目录地图）

## 2. 按改动页面 / 组件按需加读

| 改动页面 / 组件 | 必读规格与防御模式 |
|---|---|
| 阅读器、流式问答、行内引用角标与原文跳页（`ReaderPage.tsx`、`ChatPage.tsx`、`QaPanel.tsx`、`MarkdownWithCitations.tsx`、`PdfPageCanvas.tsx`、`ParsedPanel.tsx`） | [defensive-patterns/frontend-ui.md](../docs/defensive-patterns/frontend-ui.md) + [rag-and-agent.md](../docs/rag-and-agent.md)（§4 引用核验与定位） |
| API 契约、多供应商模型选择与方法论（`api/client.ts`、`api/schema.d.ts`、`SettingsPage.tsx`、`ModelSelector.tsx`、`MethodologiesPage.tsx`） | [architecture.md](../docs/architecture.md)（§4 多模型调度、§5 核心 API） |
| 评测监控台与飞轮埋点（`EvalsPage.tsx`、`api/telemetry.ts`） | [evaluation-and-observability.md](../docs/evaluation-and-observability.md) + [security-and-privacy.md](../docs/security-and-privacy.md)（§4） |

## 3. 历史踩坑检索与验证门禁

- **先查历史经验**：列出 `../.agents/notes/` 下的文件名，仅点开与前端交互或引用渲染相关的笔记（详见 [../.agents/notes/AGENTS.md](../.agents/notes/AGENTS.md)）。
- **最小验证门禁**：按 [../docs/testing.md](../docs/testing.md) 执行 `cd frontend && npm run typecheck && npm run lint && npm run test && npm run build`；代码验证完成前冻结文档写入。
