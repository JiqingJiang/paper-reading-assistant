# 通用研发规范（`CG-G*`）

- **`CG-G1` 架构依赖方向不可逾越**：`app/domain/` 零外部框架与内部包依赖；`app/api/routers/` 只调用 `services/`、`domain/`、`api/deps.py` 与 `config.py`；`langgraph` 仅限 `app/agent/`；`mineru` / `magic_pdf` 仅限 `app/adapters/parsers/`；`workers/` 与 `api/routers/` 互不导入。由 `backend/tests/test_architecture_rules.py` 机械守护。
- **`CG-G2` 多租户隔离与零泄密**：所有向量检索、文件存储与 Agent 工具调用必须强制传入并校验 `user_id` 与允许的 `paper_id` 列表；严禁提交 `.env`、`data/`、`backend/data/`、`*.db*`、私有论文与任何密钥。
- **`CG-G3` 编码期文档冻结，收口后显式同步**：开发功能、排查 Bug 或试探方案期间，**严禁自动新建临时计划文件、严禁边改代码边反复修改 `docs/`、严禁自动写入 `.agents/notes/`**；只有在代码验证通过并经用户确认（或显式调用 `/sync`）后，才一次性同步受影响的 `docs/` 活规格或沉淀 `.agents/notes/`。
- **`CG-G4` 实测证据优先于宣称**：未运行对应验证命令并确认输出通过前，禁止宣称修复完成；改动仅跑命中改动面的最小精准门禁，不虚报未运行的检查。
- **`CG-G5` 跨平台兼容与 Git 纪律**：路径操作使用 `pathlib.Path`，禁止硬编码 `/` 或无兜底调用单平台命令；日常开发在特性分支进行，改动默认保留在工作区等待用户确认（或显式调用 `/commit`）后再提交，使用中文 Conventional Commits。
