---
name: spec
disable-model-invocation: true
description: ONLY invoke when the user explicitly runs /spec (or $spec). Do NOT trigger automatically from natural language. Reads relevant living specs in docs/ and aligns a concise SDD change specification and implementation plan in chat before writing code.
---

# SDD 规格对齐与方案规划（`/spec`）

当用户显式调用 `/spec` 时，在**不动业务代码、不乱建磁盘文件**的前提下，基于 `docs/` 活规格与当前代码对齐设计方案。

## 执行步骤

1. **按需定点加载上下文（禁止全仓盲扫）**
   - 按 [AGENTS.md](../../../AGENTS.md)、[backend/AGENTS.md](../../../backend/AGENTS.md) 或 [frontend/AGENTS.md](../../../frontend/AGENTS.md) 路由表，只读取与本次需求直接相关的 `docs/` 规格章节、`.agents/notes/` 相关历史笔记以及受影响的入口源码文件。
   - 若需求存在关键歧义（会影响数据结构、接口契约或用户体验的二选一决策），先用平实简短的问题向用户确认，不自行脑补复杂设计。

2. **在对话中输出一页纸 SDD 方案（默认不落盘）**
   - **默认直接在聊天窗口输出方案**，**严禁**在 `docs/` 或项目根目录自动创建临时计划文件。
   - 方案控制在 1 页以内，只写实质性决策：
     1. **目标与规格契约变更**：本次要解决什么问题；涉及哪些 API / 数据表 / SSE 事件 / 组件状态变化（对照现有 `docs/` 哪一节）。
     2. **最小改动文件清单**：列出预计新增或修改的具体文件路径及每处的核心职责（遵守 [CG-G1](../../../docs/core-guidelines/general.md) 架构依赖铁律）。
     3. **边界与避坑检查**：对照 `docs/defensive-patterns/` 与 `.agents/notes/`，指出需要防范的边界条件（如多租户隔离、流式顺序、跨语言/降级兜底）。
     4. **验证门禁**：按 [docs/testing.md](../../../docs/testing.md) 列出完成后将运行的最小测试命令。

3. **停下等待用户拍板**
   - 输出方案后**立即停止并等待用户确认**（除非用户在本次 `/spec` 指令中已明确写了“出完方案直接实现”）。
   - 用户确认开始实现后，只改代码与测试，开发期间保持文档冻结（待用户验收后再通过 `/sync` 同步 `docs/`）。
