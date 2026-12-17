# AGENTS.md — Scripts (`scripts/`)

本目录存放本地启动、环境预检、压测与 Agent 上下文机械校验脚本：

- `verify_agent_context.py`：校验根 `AGENTS.md` 行数预算、`CLAUDE.md` 与 `.claude/skills` 软链接、`.agents/notes/` 格式、`.agents/skills/` 显式触发配置（`disable-model-invocation: true`）以及全仓活跃文档相对链接。由 `backend/tests/unit/test_agent_context.py` 随 `pytest` 自动执行。
- `start.sh` / `start.ps1` / `start.bat` / `preflight.py`：本地跨平台一键启动与环境预检脚本（对应 [../docs/development-and-deployment.md](../docs/development-and-deployment.md)）。
- `loadtest.py` / `backup.sh` / `deploy_hf_space.sh`：压测、备份与云端演示部署脚本。

修改或新增脚本须遵守 [../docs/core-guidelines/general.md](../docs/core-guidelines/general.md) 中的 `CG-G5` 跨平台兼容规则（Python 脚本统一使用 `pathlib.Path`）。
