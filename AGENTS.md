# AGENTS.md — PaperLens（学术文献研读助手）AI 研发规范

本项目采用 **SDD（Spec-Driven Development，规范驱动开发）**。所有参与本项目的 AI 编码助手（Antigravity / Claude Code / Codex / Cursor 等）**必须严格遵守本文件**。默认使用中文汇报，技术术语保留英文。

---

## 1. 单一事实源（Source of Truth）

1. `specs/01` ～ `specs/12` 与 `docs/` 技术文档中心是本项目的核心开发依据。**禁止凭猜测增删核心契约、破坏分层边界或偏离接口定义。**
2. 任何需求、数据结构、接口、提示词或评测阈值的实质性变更，必须**先同步更新对应 `specs/` 与 `docs/` 文档**，确保代码与文档始终一致。
3. 每次开始工作前，必读：
   - 本文件 `AGENTS.md`
   - `docs/README.md` 及当前任务对应的技术文档（`docs/architecture.md`、`docs/rag-and-agent.md`、`docs/evaluation-and-observability.md`、`docs/development-and-deployment.md`）
   - 当前任务涉及的 `specs/01` ～ `specs/12` 对应章节

---

## 2. 开发与验证流程

### 阶段一：编码前对齐实现计划
在进入任何非琐碎任务编码前，先阅读相关 `specs/`、`docs/` 与受影响代码，并给出简明实现计划（≤ 1 页），包含：
- 目标功能 / 需求编号与对应文档章节；
- 计划新建或修改的文件清单；
- 计划运行的测试与评测验证命令；
- 发现的文档与代码差异或外部依赖版本注意事项。

### 阶段二：实测验证后再宣告完成
每个功能切片完成后，**必须附带真实运行验证结果**，包含：
- 后端：`uv run ruff check app tests`、`LLM_API_KEY="" uv run pytest -q`（含 `tests/test_architecture_rules.py` 5 条架构门禁）；
- 前端：`npm run typecheck`、`npm run lint`、`npm run test`、`npm run build`；
- 检索/解析/提示词/Agent 改动：附 `smoke20 --gate` 或 `arxiv_bench30` 实测对比结果。

**无真实运行输出禁止宣称“完成”；未经确认禁止向远程仓库执行破坏性操作（如 `git push --force`）。**

---

## 3. 核心工程红线（不可违背）

1. **架构分层**：严格遵守 `docs/architecture.md` 与 `specs/02-architecture.md` 的 5 条依赖方向铁律（`domain/` 零外部依赖；`api/routers/` 只调 `services/`；`langgraph` 仅限 `agent/`；`mineru` 仅限 `adapters/parsers/`；`workers/` 与 `api/routers/` 互不导入）。每次提交前必跑 `pytest tests/test_architecture_rules.py`。
2. **核心技术栈边界**：向量检索基于 Qdrant + 自研结构化混合检索流水线，Agent 编排基于 LangGraph，多供应商模型调度基于 LiteLLM，PDF 解析基于 MinerU / PyMuPDF，端到端评测集成官方 RAGAS；不重复造底层框架轮子。
3. **提示词集中管理**：所有 LLM/VLM 提示词必须放在 `backend/app/prompts/`，带版本号；禁止把大段提示词硬编码在业务代码里。
4. **评测驱动**：修改 `parsing/`、`indexing/`、`retrieval/`、`answering/`、`agent/`、`prompts/` 时，必须在提交说明或评测报告中给出 `smoke20` 或 `arxiv_bench30` 对比数据（仅使用公开或合成基准，严禁将私人文献指标或文本混入公开报告）。
5. **跨平台一键运行**：禁止在脚本或业务代码中硬编码 `/` 路径分隔符或仅限 macOS/Linux 的 shell 命令（如无兜底直接调用 `sed`/`lsof`）。
6. **前端视觉规范**：严格遵守 `frontend/src/styles/tokens.css` 色彩与排版令牌（明亮 SaaS 风格、`Source Serif 4` 学术阅读字体、`#fef08a` 荧光笔高亮动效），保持克制、高信息密度的学术研读体验。
7. **隐私、安全与版权红线**：
   - **严禁提交任何私有论文、个人测试数据与密钥**：`.env`、`data/`、`backend/data/`、`*.db*`、`evals/datasets/*/pdfs/`、`evals/datasets/badcases/`、`backups/` 必须始终保持在 `.gitignore` 中，提交前必查 `git status`；
   - 向量检索必须在 `adapters/vectorstore/` 层强制注入 `user_id` 与允许的 `paper_id` 过滤，严禁绕过租户隔离；
   - 综述草稿功能必须保留合规提示（反目标 A3）。

---

## 4. Git 分支与提交规范

1. **双分支开发模型（强制）**：
   - **`develop` 分支（默认开发分支）**：所有日常功能开发、缺陷修复、评测迭代与文档更新一律在 `develop` 分支进行（大型特性可从 `develop` 切出 `feat/<slug>` / `fix/<slug>`，完成后合入 `develop`）；
   - **`main` 分支（稳定发布分支）**：仅保留经过完整测试验证的稳定版本，禁止直接在 `main` 上进行零散实验性提交。
2. **文档同步**：任何架构、数据模型、接口、路由或评测指标变更，必须同步更新对应 `docs/`、`specs/` 与 `README.md`，禁止代码与文档脱节。
3. **Git 提交格式与频率**：
   - 遵循 Conventional Commits：`feat|fix|refactor|test|eval|docs|chore(<scope>): <中文摘要>`；
   - **提交信息（commit message）必须使用中文**，专有名词或技术术语可保留英文（如 `feat(ui): 重构 C 端工作区视觉并支持会话标题编辑`）；
   - **禁止每次小改都自动提交**：AI 助手完成改动后默认保留在工作区，等待用户确认后再统一提交；单个开发分支保持精简的里程碑提交（通常 4～6 条），避免零碎刷屏。
