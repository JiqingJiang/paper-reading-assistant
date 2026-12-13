# AGENTS.md — PaperLens（学术文献研读助手）AI 研发宪法

本项目采用 **SDD（Spec-Driven Development，规范驱动开发）**。所有参与本项目的 AI 编码助手（Antigravity / Claude Code / Codex / Cursor 等）**必须严格遵守本文件**。默认使用中文汇报，技术术语保留英文。

---

## 1. 单一事实源（Source of Truth）

1. `specs/01` ～ `specs/11` 是本项目的唯一开发依据。**禁止凭猜测增删功能、更换技术栈或偏离接口契约。**
2. 任何需求、数据结构、接口、提示词或评测阈值的变更，必须**先更新对应 `specs/` 或新增 `docs/decisions/ADR-*.md`**，经人类确认后再修改代码。
3. 每次开始工作前，必读：
   - 本文件 `AGENTS.md`
   - `specs/11-milestones-and-acceptance.md`（确认当前里程碑与 DoD）
   - 当前任务涉及的 `specs/` 与 `docs/decisions/`
   - `docs/devlog/` 中最近 1 篇日志（了解上次停在哪里）

---

## 2. 两道停工授权红线（Hard Gates）

### Gate 1：先出 ExecPlan，批准后再改代码
在进入任何里程碑或非琐碎任务编码前，**必须先只读调研并提交一份 `ExecPlan`**（≤ 1 页），包含：
- 目标里程碑 / FR 编号与对应 spec 章节；
- 计划新建/修改的文件清单；
- 本次会编写的测试与验收命令；
- 发现的任何 spec 模糊点或外部依赖版本差异（如 MinerU/LlamaIndex 当期 API）。

**未获得人类明确批准前，禁止编写业务代码或安装依赖。**

### Gate 2：实测交账，批准后再合并/打 Tag
每个里程碑或功能切片完成后，**必须提交实测交账单**，包含：
- 实际运行命令与原始关键输出（`pytest`、`ruff`、`mypy`、`test_architecture_rules.py`、`vitest`/`playwright`、`smoke20` 等）；
- UI 或解析可视化改动必须附真实截图路径（存入 `docs/devlog/assets/`）；
- 对应的 `docs/devlog/YYYY-MM-DD-<topic>.md` 与 `docs/modules/<module>.md` 更新。

**无真实运行输出禁止宣称"完成"；未获人类批准禁止 `git push` 或打里程碑 Tag。**

---

## 3. 核心工程红线（不可违背）

1. **架构分层**：严格遵守 `specs/02-architecture.md §2` 的 5 条依赖方向铁律（`domain` 零外部依赖；LlamaIndex 不越界；MinerU 只在 `adapters/parsers/`）。每次提交前必跑 `pytest tests/test_architecture_rules.py`。
2. **不造轮子，专注亮点**：RAG 底座用 LlamaIndex + Qdrant，PDF 版面分析用 MinerU；不得自己重造 Agent 框架或训练模型。
3. **提示词集中管理**：所有 LLM/VLM 提示词必须放在 `backend/app/prompts/`，带版本号；禁止把大段提示词硬编码在业务代码里。
4. **评测驱动**：修改 `parsing/`、`indexing/`、`retrieval/`、`answering/`、`prompts/` 时，必须在提交说明中附 `smoke20` 评测对比结果（M5 之前附 fixtures 集成测试结果）。
5. **跨平台一键运行**：禁止在脚本或业务代码中硬编码 `/` 路径分隔符或仅限 macOS/Linux 的 shell 命令（如无兜底直接调用 `sed`/`lsof`）。
6. **视觉反 AI 味**：前端严格遵守 `specs/08-frontend-ux.md` 的色彩令牌、衬线阅读字体与禁止清单（禁止紫色渐变、卡片墙、AI 星星加载图标、全大写小标签）。
7. **安全与版权**：
   - 严禁把 `.env`、API Key、第三方非开放许可 PDF 提交进 Git；
   - 向量检索必须在 `adapters/vectorstore` 层强制注入 `user_id` 过滤；
   - 综述功能必须保留合规提示（反目标 A3）。

---

## 4. 留痕与 Git 规范

1. **Devlog 留痕**：每个里程碑至少产出一篇 `docs/devlog/YYYY-MM-DD-m<N>-<slug>.md`，记录：做了什么、遇到的真实坑与解决办法（例如 MinerU 某版本字段差异）、测试与评测数据、截图索引。
2. **模块活地图**：每落地一个核心模块，同步更新 `docs/modules/<module>.md`（记录真实数据流、外部依赖版本与字段映射），禁止写完代码不更新文档。
3. **Git 提交**：
   - 遵循 Conventional Commits：`spec|feat|fix|refactor|test|eval|docs|chore(<scope>): <摘要> [FR-xx]`；
   - 按原子任务频繁提交，禁止一个里程碑塞进 1 个巨型 commit；
   - 里程碑签收后在 `main` 上打 `specs/11-milestones-and-acceptance.md` 规定的 Tag。
