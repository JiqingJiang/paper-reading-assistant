---
name: review
disable-model-invocation: true
description: ONLY invoke when the user explicitly runs /review (or $review). Do NOT trigger automatically from natural language. Reviews uncommitted workspace changes against PaperLens Core Guidelines, Defensive Patterns, and testing gates.
---

# 工作区独立代码审查与验证核查（`/review`）

当用户显式调用 `/review` 时，针对**当前工作区尚未提交的真实改动**（而非旧历史 commit）执行严格的工程审查与验证门禁核查。

## 执行步骤

1. **采集当前真实改动面**
   - 运行 `git status -s` 与 `git diff HEAD`（若有新建未跟踪源码文件，一并纳入审查范围；若用户在命令中指定了特定分支或 commit 范围，则按用户指定范围审查）。
   - 若改动文件较多，优先派发只读 `research` 子代理（或在不带自我辩护偏见的独立视角下）逐文件审视 diff，节省主会话上下文。

2. **对照项目硬规范逐项核查**
   - **架构与安全（`CG-G1` / `CG-G2`）**：是否违反 [docs/core-guidelines/general.md](../../../docs/core-guidelines/general.md) 的 5 条依赖方向铁律？所有检索、存储与工具调用是否严格过滤 `user_id` 与 `paper_id`？是否混入 `.env`、`data/`、`*.db*`、`.DS_Store` 或硬编码密钥？
   - **模块规范与防御模式**：
     - 后端改动核对 [backend.md](../../../docs/core-guidelines/backend.md)、[prompt.md](../../../docs/core-guidelines/prompt.md) 与 [defensive-patterns/](../../../docs/defensive-patterns/README.md)（如 `active_llm` 透传、SSE 事件顺序、缓存加锁与瞬时降级不缓存、块级引用核验）；
     - 前端改动核对 [frontend.md](../../../docs/core-guidelines/frontend.md) 与 [frontend-ui.md](../../../docs/defensive-patterns/frontend-ui.md)（设计令牌、引用正则避开 Markdown 链接、类型同步）。
   - **逻辑缺陷与回归覆盖**：边界输入（空证据、跨语言、并发、超时降级）是否安全？核心修复或新逻辑是否有对应测试覆盖？

3. **核查最小实测门禁**
   - 按 [docs/testing.md](../../../docs/testing.md) 运行命中当前改动面的静态检查与自动化测试（若本轮尚未运行过），拿真实命令输出说话，绝不凭肉眼猜测“应该能过”。

4. **输出分级审查结论（不擅自乱改文档或自动提交）**
   - 按严重度输出精简清单（每条注明 `文件路径:行号`、违背的规则编号或具体故障后果、修复建议）：
     - **Critical（必改阻断）**：架构越界、租户越权/泄密、真实崩溃或测试失败；
     - **Important（重要隐患）**：边界漏判、契约不一致、缺失关键回归测试；
     - **Minor（可选优化）**：局部冗余或可读性小建议（无问题则直接写“无”）。
   - 最后给出明确结论：**可进入收口（`/sync` / `/commit`）** 或 **需先修复上述阻断项**。
