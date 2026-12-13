# 11 · 里程碑、验收清单与 Git 版本策略（Milestones & Acceptance）

> 状态：v0.1 · 本项目按 **7 个里程碑（M0–M6）** 增量交付。每个里程碑结束必须同时完成：**代码 + 自动化测试 + 实测证据（截图/日志/评测报告）+ devlog 留痕 + Git Tag**，经人工验收确认后方可进入下一里程碑。

## 1. 里程碑总览

| 里程碑 | 名称 | 核心交付 | 覆盖 FR | Git Tag |
|---|---|---|---|---|
| **M0** | 规格冻结与项目初始化 | 全部 `specs/`、ADR、AGENTS.md、devlog 模板、评测骨架 | — | `v0.1.0-spec` |
| **M1** | 工程骨架、账号与文献库 | 后端分层骨架、架构门禁测试、SQLite/PG 迁移、JWT 认证、PDF 上传与去重、DB 任务队列、前端登录与文献库表格页、CI | FR-01, 02, 03(P0), 04(骨架), 31(env) | `v0.2.0-m1-foundation` |
| **M2** | 复杂 PDF 解析引擎与可视化 | MinerU `pipeline` 适配器 + 统一文档模型 + P1–P8/P10/P13/P14 后处理 + 质量报告 + 阅读器 PDF 预览 + 版面框叠加 + 结构化解析面板 | FR-04, 05, 06, 07 | `v0.3.0-m2-parsing` |
| **M3** | 结构感知索引、检索与带引用单篇问答（MVP） | 结构感知切块 + 上下文标题 + Qdrant 混合检索 + bge-reranker + 跨语言查询扩展 + 带引用流式生成 + 引用精确高亮定位 + 引用核验 + 拒答 + 单篇阅读器问答闭环 | FR-10, 12, 13, 14, 16 | `v0.4.0-m3-mvp-qa` |
| **M4** | Agentic 研究引擎、跨篇问答与工作流 | LangGraph 自适应研究 Agent（6 工具 + 自反思 + 护栏 + 时间线）+ 跨篇问答（论文配额）+ 选中即问 + 速读卡 + 多篇对比表（含导出）+ 综述草稿（Human-in-the-Loop + GB/T 7714 & APA + docx）+ 笔记 + arXiv/DOI 导入 + 反馈 | FR-03(P1), 11, 15, 17, 18, 20, 21, 22, 23, 33 | `v0.5.0-m4-agentic-workflows` |
| **M5** | 五层评测体系、消融实验与评测台 | 评测运行器（CLI + `--gate`）+ 数据集下载/构建脚本（含 `multihop_qa60`）+ 裁判校准 + 全量基线报告 + 核心消融实验报告（含 `E-A1` RAG vs Agentic RAG）+ 网页评测台 + 后台用量/配额/模型配置 | FR-30, 31(UI), 32 | `v0.6.0-m5-evals` |
| **M6** | 跨平台一键启动、Docker 部署与生产硬化 | Windows/macOS 一键启动脚本与 preflight + Docker Compose（含 GPU 覆盖与备份恢复脚本）+ 压测报告 + 安全测试 + 完整视觉与无障碍验收 | 10-NFR 全部 | `v1.0.0` |

---

## 2. 分阶段验收清单（Definition of Done）

### M1 · 工程骨架、账号与文献库
- [ ] `backend/`、`frontend/`、`scripts/` 目录严格符合 `02-architecture.md §4`。
- [ ] `tests/test_architecture_rules.py` 通过，且故意在 `domain` 中引入 `fastapi` 时测试失败。
- [ ] Alembic 迁移在 SQLite 与 PostgreSQL 上均能从空库升级到 head。
- [ ] 注册、登录、刷新令牌、邀请码模式、首个用户自动管理员均有集成测试并通过。
- [ ] PDF 上传校验文件头 `%PDF-`、大小与页数限制、同用户 SHA-256 去重；越权访问返回 404。
- [ ] DB 任务队列支持多 worker 竞争与心跳超时回收（07 §5 集成测试通过）。
- [ ] 前端 `/login`、`/library`、`/collections/:id` 符合 `08-frontend-ux.md` 设计令牌与文案原则（非卡片墙、无禁止项）。
- [ ] OpenAPI schema 导出并生成前端 TypeScript 类型，无类型错误。

### M2 · 复杂 PDF 解析引擎与可视化
- [ ] `backend/tests/fixtures/pdfs/` 备齐 D1–D8 共 8 类开放许可样例 PDF，附 `LICENSES.md`。
- [ ] MinerU 适配器落地，在 M2 devlog 中记录真实字段映射与坐标系验证过程。
- [ ] P1–P8、P10、P13、P14 后处理全部实现并通过单元测试（每步 ≥ 5 用例，覆盖中英文）。
- [ ] 启发式阅读顺序在单栏、双栏、D3 混排单测全部通过；`ORDER_REPAIR=auto/off` 可切换。
- [ ] 8 类 fixtures 跑通完整解析，满足 `03-document-parsing.md §8` 全部断言。
- [ ] 前端阅读器（`/papers/:id`）可流畅浏览 PDF，目录联动、右侧结构化解析面板（表格 HTML + KaTeX 公式）、"版面框"叠加层与原文对齐。
- [ ] 截图（含 D1 双栏、D3 混排、D4 中文期刊、D6 表格的版面框叠加图）存入 `docs/devlog/`。

### M3 · 索引、检索与带引用单篇问答（MVP）
- [ ] 结构感知切块（`structure`）与基线切块（`fixed`）均实现并可配置切换；单测覆盖率 ≥ 80%。
- [ ] Qdrant 嵌入模式与服务模式均可运行；`user_id` 强制过滤有单测防绕过。
- [ ] 混合检索（dense + BM25 sparse）+ RRF + bge-reranker + 跨语言查询扩展跑通；中文问英文 fixtures 论文，目标段落进入 top-8。
- [ ] SSE 流式回答严格遵守 `05-answering-and-citation.md §6` 事件顺序；越界引用自动删除并计入指标。
- [ ] 句子级高亮定位（PyMuPDF `search_for` + 退化）在 fixtures 上 `exact+fuzzy` ≥ 80%。
- [ ] 批量引用核验（`supported / partial / unsupported`）+ 严格模式 + 三种拒答触发条件全部通过集成测试。
- [ ] `qa_traces` 完整记录每次问答链路。
- [ ] Playwright E2E：打开论文 → 提问 → 等待流式回答与核验 → 点击引用角标 → PDF 跳转并出现高亮。

### M4 · Agentic 研究引擎、跨篇问答与研究工作流
- [ ] LangGraph 状态图（`app/agent/`）落地，不泄漏 LangGraph 类型到外部（`test_architecture_rules.py` 校验）；简单问题走 Fast RAG，多跳/计算问题进 Agentic Loop。
- [ ] 6 个学术工具（`search_papers / read_section / table_query / python_calc / inspect_figure / lookup_external_ref`）与 AST 安全计算校验、步数/Token/超时护栏、租户隔离单测全部通过。
- [ ] 前端支持 `自动 / 快速 / 深度研究` 模式切换，SSE `agent_plan` / `agent_step` 实时渲染可折叠研究过程时间线。
- [ ] 跨篇问答按论文配额分配上下文，引用显示论文短名，右侧来源面板支持切换论文预览。
- [ ] PDF 划选文字触发"解释 / 翻译 / 找相关论述 / 存为笔记"。
- [ ] 速读卡自动生成（可关闭），论文未提及局限时明确输出"论文未明确说明"。
- [ ] 多篇对比表（SSE 逐格填充、单格重生成、手动编辑、Markdown/CSV/Excel 导出）全部可用。
- [ ] 综述草稿三步流程（LangGraph Checkpoint 支持提纲确认中断点 → 逐节生成 → 参考文献表），GB/T 7714-2015 与 APA 7 单测 ≥ 12 条用例，Word/Markdown 导出正常，合规提示醒目。
- [ ] 笔记 CRUD + 引用恢复 + 导出；arXiv ID / DOI 导入可用；用户反馈入库。

### M5 · 五层评测体系、消融实验与评测台
- [ ] 所有数据集（`09-evaluation.md §2`，含 `multihop_qa60`）具备下载/构建脚本与 `DATASET_CARD.md`，`evals/ANNOTATION_GUIDE.md` 完备。
- [ ] CLI 评测运行器（`run / ablation / compare / --gate`）可用，支持解析与索引缓存、断点续跑。
- [ ] `smoke20` 能在 5 分钟内跑完，且 `--gate` 在故意退化配置下返回非零退出码。
- [ ] 裁判校准报告入库（100 条人工对比，计算 Cohen's κ）。
- [ ] 全量基线报告 + 核心消融实验报告（E-P1、E-C1、E-R1、E-R2、E-G1、**E-A1**）入库 `evals/reports/`，含 95% bootstrap 置信区间与配对检验 p 值。
- [ ] 网页评测台（`/admin/evals`）支持运行列表、多配置对比着色、逐题明细筛选。
- [ ] 管理员后台：模型配置（含测试连通性）、用户与邀请码管理、用量统计与每日配额。

### M6 · 跨平台一键启动、Docker 部署与生产硬化
- [ ] `scripts/start.sh`、`start.ps1`、`start.bat` 与 `preflight.py` 在干净的 macOS 与 Windows 11 环境实测通过（附截图/日志）。
- [ ] `deploy/docker-compose.yml`（含 `docker-compose.gpu.yml`、`nginx.conf`、`scripts/backup.sh`、`deploy/README.md`）在 4C16G 服务器实测部署与备份恢复演练通过。
- [ ] 20 并发 SSE 压测报告达标（`10-nfr-deployment-security.md §1`）。
- [ ] 安全测试全部通过（越权、伪造 PDF、超大文件、限流、提示词注入、`pip-audit`、`npm audit`）。
- [ ] 4 个核心页面 1440×900 视觉审查通过，Lighthouse 无障碍 ≥ 90。
- [ ] `specs/`、`docs/` 与 `README.md` 同步到最终状态，无过时信息。

---

## 3. Git 分支与提交留痕规范

1. **分支策略**：
   - `main` 始终保持可运行、测试通过的状态；
   - 每个里程碑在 `feat/m<N>-<slug>` 分支开发，验收通过后以 `--no-ff` 合并回 `main` 并打轻量/附注 Tag（`git tag -a v0.x.0-mX-... -m "..."`）。
2. **提交信息格式（Conventional Commits）**：
   ```text
   <type>(<scope>): <简明中文或英文标题> [FR-xx]

   - 做了什么（关键改动）
   - 依据：specs/XX-*.md §Y
   - 验证：pytest / playwright / smoke20 结果摘要
   ```
   允许的 `type`：`spec`、`feat`、`fix`、`refactor`、`test`、`eval`、`docs`、`chore`。
3. **禁止大杂烩提交**：单个 commit 聚焦一个原子改动（例如一个后处理步骤、一个 API 路由组、一个前端组件）；禁止在未跑测试的情况下提交。
4. **Spec 变更先行**：若实现中发现必须调整架构、字段或接口，**先提交 `spec(...)` 或 `docs(adr)` 的 commit（或同一 PR 内先改 spec）**，再改代码，确保 Spec 始终是单一事实源。
