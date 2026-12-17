---
name: commit
disable-model-invocation: true
description: ONLY invoke when the user explicitly runs /commit (or $commit). Do NOT trigger automatically from natural language. Runs safety/privacy and agent-context checks, confirms staging scope if mixed changes exist, and creates a clean Chinese Conventional Commit.
---

# 安全门禁检查与规范提交（`/commit`）

当用户显式调用 `/commit` 时，按以下安全闭环整理工作区并完成本地 Git 提交（未经用户额外明确要求，**不自动执行 `git push`**）。

## 执行步骤

1. **查看工作区与分支状态**
   - 运行 `git status -s` 与 `git branch --show-current`。
   - 若当前在 `main` 分支，先提醒用户日常开发应在 `develop` 或特性分支进行，确认后再继续。

2. **安全、隐私与垃圾文件拦截（`CG-G2` 硬红线）**
   - 检查待暂存文件中是否包含严禁入库的路径：`.env`、`data/`、`backend/data/`、`*.db*`、私有论文 PDF、`evals/datasets/badcases/`、`backups/`、`.DS_Store`、`__pycache__/`。
   - 若发现 `.DS_Store` 等系统杂项文件，绝不将其 `git add` 入库；若发现疑似密钥或私有数据，立即中止并告警。

3. **运行上下文与基础机械校验**
   - 涉及 `AGENTS.md`、`docs/`、`.agents/` 改动时，必跑 `python3 scripts/verify_agent_context.py`。
   - 涉及 `backend/` 架构导入变动时，确保 `cd backend && LLM_API_KEY="" uv run pytest -q tests/test_architecture_rules.py tests/unit/test_agent_context.py` 通过。

4. **确认暂存边界并执行中文 Conventional Commit**
   - **防混杂打包**：若工作区同时存在两类完全不相关的改动（例如“业务功能代码”与“研发流程文档”混在一起，且用户未指明是全量一并提交还是拆成两个独立 commit），先简明列出分组建议请用户拍板，绝不盲目 `git add -A`。
   - 若改动主题单一（或用户已明确提交范围），按精确文件列表 `git add <files>`，并使用**中文 Conventional Commits** 提交：
     - 格式：`<type>(<scope>): <简明中文摘要>`（`type` 取 `feat` / `fix` / `refactor` / `docs` / `test` / `chore`）。
   - 提交完成后运行 `git log -n 1 --stat` 向用户汇报 commit hash 与包含的文件摘要。
