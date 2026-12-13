# ADR-0006 · Agentic 编排选型：LangGraph + 自适应路由

- 状态：accepted
- 日期：2026-12-13

## 背景
单纯的一次性检索 RAG 难以应对学术阅读中的多跳推理、跨章节精读、表格数值计算、图表视觉核查以及外部参考文献核验等真实需求。我们需要引入 Agentic 能力，同时遵守"不造 Agent 框架轮子"和"可观测、可评测、成本可控"的原则。

## 备选方案
1. **手写 `while` 循环调 Function Calling**：实现快，但缺少显式状态图、checkpoint 持久化（Human-in-the-Loop）和可视化调试能力，简历与工程规范性较弱。
2. **AutoGen / CrewAI 多角色拟人对话**：角色寒暄消耗大量 Token、执行路径不可控、难以做确定性评测与低延迟在线问答。
3. **LangGraph（状态图编排）+ 自适应路由**：
   - 简单问题走 Fast RAG 旁路，保证 2–5s 低延迟与低成本；
   - 复杂问题进入显式 `Planner → Tool Executor → Reflector → Synthesize` 状态图，带硬性步数/Token/超时护栏；
   - 原生支持 `checkpoint` 与 `interrupt`，自然承接综述大纲确认等 Human-in-the-Loop 场景；
   - 与 LlamaIndex（索引/检索底座）互补，是目前校招与工业界最受认可的组合之一。

## 决策
选择方案 3（LangGraph + 自适应路由），并将 LangGraph 严格隔离在 `backend/app/agent/` 边界内。

## 后果
- 优势：显著提升多跳问答与复杂研究任务能力；提供清晰的轨迹可视化与 `E-A1`（RAG vs Agentic RAG）消融对比素材，大幅提升求职与科研价值。
- 代价：引入 `langgraph` 依赖，增加了多步延迟与 Token 消耗，必须通过自适应路由与硬预算护栏加以控制。
