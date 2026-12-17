---
name: debug
disable-model-invocation: true
description: ONLY invoke when the user explicitly runs /debug (or $debug). Do NOT trigger automatically from natural language. Systematic root-cause investigation workflow before modifying code.
---

# 系统化根因排查（`/debug`）

当用户显式调用 `/debug` 时，严格遵循**「未拿到根因证据前，绝不猜着改代码」**的原则。

## 四步排查闭环

### 1. 查既有暗坑与收集现场证据
- 按 [AGENTS.md](../../../AGENTS.md) 路由先读对应模块的 [docs/defensive-patterns/](../../../docs/defensive-patterns/README.md) 以及 [`.agents/notes/`](../../notes/AGENTS.md) 下的历史踩坑笔记，确认是否为已知机制回归。
- 完整阅读报错堆栈、日志、测试失败输出或最近改动（`git status` / `git diff`），用最小单测或命令稳定复现问题。

### 2. 沿数据流追踪真根因（不做表象打补丁）
- 跨多层链路（如前端 `QaPanel` → FastAPI SSE → `ChatService` → `RetrievalPipeline` / `AgentRunner` → `CitationVerifier`）时，在模块边界核对实际输入与输出是哪一层开始偏离规格契约。
- 对比正常路径与异常路径的差异，形成单一、可验证的根因结论。若连续 2 次假设被证伪，立即停下向用户汇报已排除项与架构层面的疑问，不叠加脏补丁。

### 3. 最小修复与回归单测
- 向用户简明说明定位到的**真根因**与修复点。
- 实施最小范围代码修复（遵守 [docs/core-guidelines/](../../../docs/core-guidelines/README.md)），并补充一条能锁住该根因的回归测试（确保没修复前会失败、修复后通过）。
- **硬红线**：排查与修复期间**严禁新建或修改 `docs/` 与 `.agents/notes/`**，严禁自动 `git commit`。

### 4. 实测验证
- 按 [docs/testing.md](../../../docs/testing.md) 运行命中改动面的验证命令，贴出真实通过结果，交由用户体验确认（待用户确认修好后，若根因具有长期避坑价值，再由用户按需触发 `/sync` 沉淀）。
