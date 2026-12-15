# 09 · 评测体系（Evaluation）

> 状态：v0.2 · 已同步官方 `ragas` 库集成、开源 3 篇 arXiv 论文 30 题六分类基准（`arxiv_bench30`）、优化前后实测对照与全链路 Trace 监控回流。

## 1. 原则

1. **五层评测**：解析 → 检索 → 生成/引用 → 工作流 → **Agent 轨迹与多跳推理**，逐层定位问题（答错了，是没解析对、没检索到、工具调错了，还是生成时乱说）。
2. **每个指标都有脚本**，能一条命令复现；报告入库（`evals/reports/`），记录 git commit、配置哈希、模型名、prompt 版本、费用。
3. **LLM 裁判必须校准**：用人工标注样本计算与人工的一致性，一致性不达标的裁判指标不得作为结论依据。
4. **裁判模型与生成模型不同家族**，温度 0。
5. **阈值修改要留痕**：首次基线跑出后，可以调整 §8 的初始阈值，但必须写 ADR 说明理由，禁止悄悄调低。
6. **统计上站得住**：报告均值的同时给出 95% bootstrap 置信区间；关键对比（消融实验）做配对 bootstrap 检验，报告 p 值。

## 2. 评测数据集

所有数据集以 JSONL 存放在 `evals/datasets/<name>/`，每个数据集附 `DATASET_CARD.md`（来源、许可、规模、构建方法、已知局限）。公开数据集用下载脚本获取，**不把第三方 PDF 提交进仓库**。

| 名称 | 来源 | 规模（目标） | 用途 |
|---|---|---|---|
| `parse_omnidoc_academic` | OmniDocBench 中学术论文类页面（中英文） | 按官方发布格式取学术论文类全部页面 | 解析：文本、阅读顺序、表格 |
| `parse_inhouse30` | 自建：D1–D8 共 30 份 PDF，逐页标注阅读顺序（块文本前缀序列）、图表数量、6 张表格的标准 HTML | 30 份 / 约 300 页 | 解析：贴近真实使用场景的困难样本 |
| `qasper_dev200` | QASPER（英文 NLP 论文问答，含证据段落与"不可回答"标注），按 arXiv ID 下载对应 PDF | 约 50 篇论文 / 200 问 | 检索、生成、拒答 |
| `qasper_zh100` | 从 `qasper_dev200` 抽 100 问，LLM 翻译成中文 + 人工校对 | 100 问 | 跨语言检索（中文问英文论文） |
| `zh_paper_qa200` | 自建：20 篇开放许可中文论文（D4/D5），每篇 10 问；问题类型配比：事实 40%、表格数值 20%、跨章节综合 20%、不可回答 20%；标注答案 + 证据（页码 + 原文） | 200 问 | 中文场景、表格、拒答 |
| `cross_paper30` | 自建：5 个课题（每个 4–6 篇），每个 6 道跨篇比较题 | 30 问 | 跨篇问答与论文配额 |
| `verify_pairs300` | 从系统真实输出抽取 200 个"句子-引用"对人工标注支持度 + 100 个人工构造的负例（替换引用、篡改数字） | 300 对 | 引用核验器本身的准确率 |
| `compare_gold120` | 自建：5 组 × 4 篇 × 6 维度的标准对比表 | 120 格 | 对比表单元格准确率 |
| `arxiv_bench30`（**已落地核心公开基准**） | 精选 3 篇经典开源 arXiv 论文（Attention `1706.03762` / RAG `2005.11401` / LoRA `2106.09685`，PDF 放于数据集本地 `pdfs/` 且 gitignore），覆盖 6 类题型：事实 7 / 表格数值 6 / 图表视觉 4 / 多轮指代 3 / 多片段综合 6 / 不可回答 4 | 30 问 + 3 份公开 PDF | 离线检索与端到端 RAGAS 评测、简历/面试实测口径 |
| `multihop_qa60` | 扩展规划：多跳/跨章节/表格计算/图文结合题 | 60 问 | Agentic RAG vs 单轮 RAG 消融、工具选择准确率与步数效率 |
| `smoke20` | 合成快速回归集，覆盖主要题型 | 20 问 + 3 份 PDF | CI/本地快速回归（≤ 5 分钟） |
| `badcases` | 从监控台一键沉淀的线上低分/异常 Trace 样本（`evals/datasets/badcases/items.jsonl`） | 动态增长 | 坏例回归闭环 |

### 2.1 自建数据的标注规范（写进 `evals/ANNOTATION_GUIDE.md`）
- 证据以"页码 + 原文连续片段"标注，片段需能在 PDF 中原样搜到。
- 不可回答题必须由两人确认"论文中确实没有"。
- 20% 样本双人独立标注，计算一致性（答案一致率、证据重合率），低于 0.8 时修订标注规范后重标。
- 提供标注辅助脚本：对一篇论文运行解析，导出可编辑的 JSON/表格供人工修改，减少从零标注的工作量。

### 2.2 QASPER 证据对齐
QASPER 的证据是论文全文段落文本（非 PDF 坐标）。对齐方法：把证据段落与系统 chunk 做字符级归一化后的最长公共子串/重叠率比较，重叠率 ≥ 0.5 视为命中该 chunk。对齐脚本与对齐失败率写入数据集卡片。

## 3. 解析评测（对应 03）

| 指标 | 定义 | 数据集 |
|---|---|---|
| 文本编辑距离 ↓ | 归一化编辑距离（与 OmniDocBench 口径一致） | omnidoc |
| 阅读顺序编辑距离 ↓ | 块序列的归一化编辑距离 | omnidoc、inhouse30 |
| 双栏衔接准确率 ↑ | 自建集中标注的"左栏末段 → 右栏首段"衔接点被正确衔接的比例 | inhouse30 |
| 表格 TEDS / TEDS-S ↑ | 树编辑距离相似度（含内容 / 仅结构） | omnidoc、inhouse30 |
| 页眉页脚泄漏率 ↓ | 页眉页脚文本出现在正文块中的比例 | inhouse30 |
| 图表召回率 ↑ | 检出的图/表数 ÷ 标注数 | inhouse30 |
| 元数据准确率 ↑ | 标题、第一作者、年份完全正确的比例 | inhouse30 + zh_paper_qa200 的论文 |
| 解析耗时 | 每页平均秒数（CPU / GPU 分开报告） | inhouse30 |

指标可复用 OmniDocBench 官方评测代码（若许可允许），否则按其公开口径自行实现并注明差异。

## 4. 检索与生成评测（对应 04、05）

### 4.1 检索
- **Recall@k**（k = 5、8、20）：标准证据所在 chunk 出现在前 k 的比例（多证据题按"至少命中一个"和"全部命中"分别报告）。
- **MRR**、**nDCG@8**。
- 分题型、分语言、分文档类型报告。

### 4.2 回答质量
- **QASPER 官方 Answer F1**（token 级，便于和已有工作对比，注意我们的系统是生成式，需在报告中说明可比性限制）。
- **LLM 裁判正确性**：0（错误）/ 1（部分正确）/ 2（正确且完整），评分细则写在 `prompts/judge_correctness.md`，含 3 个评分示例。
- **忠实度**：回答中的陈述被证据支持的比例（可用 RAGAS faithfulness，或复用本系统核验器的独立裁判实例）。

### 4.3 引用质量（ALCE 风格）
- **引用召回率**：事实句中，其引用集合**完整支持**该句的比例。
- **引用精确率**：所有引用中，对所在句子**确有支持作用**的比例。
- **幻觉引用率**：越界/不存在证据编号的引用占比（05 §1.4）。
- **无出处事实句率**：`uncited` 事实句占比。
- **定位精度**：`match_level ∈ {exact, fuzzy}` 的比例；在 `zh_paper_qa200` 上额外计算高亮区域与标准证据位置的重合（同页且 IoU ≥ 0.3 视为命中）。

### 4.4 拒答
- 在含不可回答题的集合上：拒答的 **Precision / Recall / F1**。
- τ 扫描曲线（τ vs F1）随报告输出，选定的 τ 写入配置。

### 4.5 工作流
- **对比表单元格准确率**：裁判按标准表判定 正确/部分/错误/错误地填"未提及"/错误地编造。
- **综述引用有效率**：综述中所有引用经核验器（以及 10% 人工抽检）判为 supported 的比例；**参考文献真实性**：参考文献表中每一条都必须对应文献库中真实存在的论文（应为 100%，否则视为严重缺陷）。

### 4.6 核验器自身
在 `verify_pairs300` 上计算核验器检测 `unsupported` 的 Precision / Recall / F1，以及三分类准确率。这决定了 FR-12 的标记是否可信。

### 4.7 裁判校准
从 `qasper_dev200` 与 `zh_paper_qa200` 中抽 100 条，人工按同一评分细则打分；报告裁判与人工的一致率和 Cohen's κ。**κ < 0.6 时必须改进裁判提示词或换裁判模型，否则该指标在报告中标注"不可靠"。**

### 4.8 效率与成本
每题平均 / P95 端到端延迟、首字延迟、每题 token 用量与估算费用（按配置中的单价表计算）。

### 4.9 Agent 轨迹与多跳推理（对应 12）
在 `multihop_qa60` 上评估：
- **多跳问答正确率**：与单轮 RAG 同集对比（`E-A1`）；
- **工具选择准确率**：实际调用的工具集合覆盖预期关键工具的比例，以及工具参数 Pydantic 首次通过率；
- **步数效率**：平均步数、无效空步占比；
- **护栏合规率**：超步数/超预算/非法参数时 100% 优雅降级、0 死循环。

## 5. 消融实验矩阵（科研版的核心素材）

每个实验只改变一个因素，其余用默认配置；在指定数据集上跑并报告配对检验。

| 编号 | 改变的因素 | 取值 | 主要观察指标 | 数据集 |
|---|---|---|---|---|
| E-P1 | 解析档位 | baseline / standard / accurate | 解析指标 + Recall@8 + 正确性 | inhouse30、qasper_dev200、zh_paper_qa200 |
| E-P2 | 阅读顺序修复 | off / auto | 阅读顺序编辑距离、双栏衔接率、Recall@8 | inhouse30、qasper_dev200 |
| E-C1 | 切块策略 | fixed / structure | Recall@8、正确性 | qasper_dev200、zh_paper_qa200 |
| E-C2 | 上下文标题 | off / on | Recall@8、MRR | 同上 |
| E-R1 | 检索方式 | dense / sparse / hybrid | Recall@k、MRR | 同上 |
| E-R2 | 重排 | none / rerank；top-k ∈ {5, 8, 12} | 正确性、引用精确率、成本 | 同上 |
| E-R3 | 跨语言查询扩展 | off / on | 中文问题 Recall@8，与英文问题的差距 | qasper_zh100 vs qasper_dev200 |
| E-G1 | 引用核验 | off / on / strict | 引用精确率、忠实度、回答完整度（正确性） | qasper_dev200、zh_paper_qa200 |
| E-G2 | 生成模型 | 2–3 个可用模型 | 正确性、引用质量、延迟、成本 | smoke20 → 全量 |
| E-A1 | 检索范式 | 单轮 Fast RAG vs Agentic RAG（LangGraph） | 多跳正确率、Recall@证据全覆盖、延迟、Token 成本 | multihop_qa60、cross_paper30 |
| E-A2 | 自反思（Reflector） | off（单轮规划调用） / on（多轮纠错） | 多跳正确率、平均步数、空步率 | multihop_qa60 |

**数据泄漏提醒**：用于选择 τ、调提示词的数据集划分出 dev 部分，最终报告在其余 test 部分上的结果；划分方式写入数据集卡片。

## 6. 评测运行器（`backend/app/evals/`）

```bash
# 运行一个评测
uv run python -m app.evals.run --dataset qasper_dev200 --config evals/configs/default.yaml --name baseline
# 跑消融（配置文件里定义因素与取值）
uv run python -m app.evals.ablation --spec evals/configs/ablation_retrieval.yaml
# 对比两次运行
uv run python -m app.evals.compare <run_id_a> <run_id_b>
# 快速回归
uv run python -m app.evals.run --dataset smoke20 --config evals/configs/default.yaml --gate
```

- **缓存分层**：解析结果按 `(pdf_sha256, parser, parser_version, options)` 缓存；索引按 `index_version` 缓存；只改检索/生成参数时不重复解析和建索引。
- **并发与断点续跑**：题目级并发（默认 4），每完成一题写一条 `eval_items`，中断后可续跑。
- **报告**：`evals/reports/<YYYYMMDD>-<name>/report.md`（指标总表、分组表、τ 曲线、最差 10 题分析）+ `metrics.json` + `items.jsonl`。
- `--gate`：与 `evals/baseline/smoke20.json` 中的基线比较，任何核心指标（Recall@8、正确性、引用精确率、拒答 F1）下降超过 3 个百分点则返回非零退出码。

**提交规则**：修改 `prompts/`、`retrieval/`、`indexing/`、`answering/`、`parsing/` 的提交，提交说明中必须附 smoke20 对比结果（或说明为何不适用）；里程碑结束时必须跑全量评测并入库报告。

## 7. 评测与链路监控台（FR-30，双 Tab）

- **Tab 1：离线评测与 RAGAS**：
  - 运行列表与触发面板（支持切换 `use_llm` 与官方 `ragas` 四项评分：`Faithfulness`、`ResponseRelevancy`、`LLMContextPrecisionWithReference`、`LLMContextRecall`）；
  - 分题型卡片（`factual` / `table_numeric` / `figure_visual` / `coreference` / `multi_fragment`）与逐题钻取明细（标准证据、命中状态、RAGAS 四项得分）。
- **Tab 2：链路监控与 Trace**：
  - 顶部 KPI 汇总（总请求、P50/P95 延迟、拒答率、平均召回分）；
  - 单条 Trace 瀑布耗时条（`rewrite/query/embed/search/rerank/agent/ttft/llm/verify`）、Agent 决策步骤、四路召回得分（Dense/BM25/RRF/Rerank）、Prompt/Thinking/Answer 快照；
  - 支持**一键转坏例**（`POST /admin/traces/{message_id}/promote-to-eval`）沉淀到 `evals/datasets/badcases/items.jsonl`。

### 7.1 已验证实测基线记录（`arxiv_bench30`，2026-12-13）

| 指标 / 题型 | 优化前 Baseline | 优化后 Optimized（参考文献入库 + 多片段拆解 + 学术同义词） | 变化 |
|---|---|---|---|
| Recall@8 | 78.21% | **91.03%** | +12.82 pp |
| All-Evidence Recall@8 | 61.54% | **76.92%** | +15.38 pp |
| MRR / nDCG@8 | 44.52% / 53.36% | **56.25% / 65.62%** | +11.73 / +12.26 pp |
| `multi_fragment`（6 题） | 44.45%（全证据 16.67%） | **88.89%（全证据 66.67%）** | +44.44 pp |
| `coreference`（3 题） | 66.67%（全证据 33.33%） | **77.78%（全证据 66.67%）** | +11.11 pp |
| `table_numeric` / `figure_visual` | 100.00% / 91.67% | **100.00% / 91.67%** | 保持稳定 |

## 8. 初始阈值（M5 首次基线后可通过 ADR 调整）

| 指标 | 数据集 | 初始目标 |
|---|---|---|
| 阅读顺序编辑距离（standard 档） | inhouse30 | ≤ 0.10，且显著优于 baseline 档 |
| 双栏衔接准确率 | inhouse30 | ≥ 0.95 |
| 页眉页脚泄漏率 | inhouse30 | ≤ 0.02 |
| 表格 TEDS（standard 档） | inhouse30 | ≥ 0.80 |
| 元数据（标题+第一作者+年份）准确率 | inhouse30 等 | ≥ 0.90 |
| Recall@8 | qasper_dev200 / zh_paper_qa200 | ≥ 0.80 / ≥ 0.85 |
| 中英跨语言 Recall@8 差距 | qasper_zh100 vs dev | ≤ 5 个百分点 |
| LLM 裁判正确性（得 2 分比例） | 两个问答集 | ≥ 0.65 |
| 引用精确率 / 召回率 | 两个问答集 | ≥ 0.85 / ≥ 0.80 |
| 幻觉引用率 | 全部 | ≤ 0.5% |
| 定位精度（exact+fuzzy） | zh_paper_qa200 | ≥ 0.80 |
| 拒答 F1 | zh_paper_qa200、qasper 不可回答子集 | ≥ 0.75 |
| 核验器 unsupported 检测 F1 | verify_pairs300 | ≥ 0.80 |
| 裁判 κ | 校准集 | ≥ 0.6 |
| 对比表单元格准确率（正确+部分） | compare_gold120 | ≥ 0.85，编造率 ≤ 2% |
| 参考文献真实性 | 综述输出 | 100% |
| Agentic 多跳正确率增益（vs Fast RAG） | multihop_qa60 | 显著提升（配对检验 p < 0.05） |
| Agent 工具选择准确率 / 死循环率 | multihop_qa60 | ≥ 0.85 / 0% |

## 9. 验收标准

1. 所有数据集有下载/构建脚本与数据集卡片；`smoke20` 能在 5 分钟内跑完。
2. M5 结束时：全量基线报告 + E-P1、E-C1、E-R1、E-R2、E-G1 五个消融实验报告入库。
3. 裁判校准报告入库，κ 达标或已按规则标注。
4. `--gate` 在故意破坏检索（如把 top-k 改为 1）时能失败。
