# 评测体系与全链路可观测监控

PaperLens 将离线评测与在线链路监控整合在同一工作台（前端 `/admin/evals` 双 Tab），形成 **“离线基准发现短板 → 定向优化复测 → 在线 Trace 排查瓶颈 → 一键转坏例回归”** 的迭代闭环。

## 1. 公开论文评测基准：`arxiv_bench30`

为避免使用私人文档导致结果不可公开复现，项目构建了基于 3 篇经典开源 arXiv 论文的 30 题离线基准集（`evals/datasets/arxiv_bench30/items.jsonl`，配套 `DATASET_CARD.md`）：

- **公开文献源**（PDF 存于数据集本地 `pdfs/` 且已 `.gitignore`，不入仓库）：
  1. *Attention Is All You Need* (`1706.03762`, 15 页)
  2. *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks* (`2005.11401`, 19 页)
  3. *LoRA: Low-Rank Adaptation of Large Language Models* (`2106.09685`, 26 页)
- **六类题型分布**：
  - `factual`（7 题）：单点事实与方法细节提取
  - `table_numeric`（6 题）：表格精确数值查证与对比
  - `figure_visual`（4 题）：架构图、曲线趋势与图注理解
  - `coreference`（3 题）：携带多轮 `history` 的指代消解追问
  - `multi_fragment`（6 题）：需要跨章节、跨正文与参考文献多处证据综合回答（标注 `gold_evidences` 数组，额外考察 `All-Evidence Recall@8`）
  - `unanswerable`（4 题）：文中未提及或前提不成立的拒答测试

此外保留 `smoke20`（20 题合成快速回归集，用于 CI `--gate` 门禁与模块消融）和 `badcases`（由监控台一键沉淀的回归坏例集）。

## 2. 官方 `ragas` 端到端评测集成

`backend/app/evals/ragas_eval.py` 直接封装官方 `ragas==0.4.4` 与 `langchain-openai`，在开启 `--use-llm --use-ragas` 时对每条样本计算四项标准指标：
1. **Faithfulness**（忠实度）：回答陈述是否完全由召回上下文支撑；
2. **ResponseRelevancy**（回答相关性）：回答是否紧扣原问题；
3. **LLMContextPrecisionWithReference**（上下文精度）：高相关证据是否排在上下文前列；
4. **LLMContextRecall**（上下文召回）：参考答案所需事实是否被召回上下文覆盖。

适配层兼容任意 OpenAI 兼容端点（如智谱、DeepSeek、OpenAI），在未配置独立 Embedding API 时提供本地确定性嵌入兜底（`_LocalFallbackEmbeddings`），保证 `ragas.evaluate` 稳定运行。

## 3. `arxiv_bench30` 定向优化前后实测对比

在 `arxiv_bench30`（30 题，离线确定性检索模式）跑出结构基线后，按题型拆解暴露出 `multi_fragment`（44.45%）与 `coreference`（66.67%）两项短板。完成 **参考文献分块入库 + 多片段路由与子问题拆解强化 + 中英学术同义词补充** 三项改动后复测结果如下：

| 指标 / 题型（题数） | Baseline (`20261213-arxiv30-structure-baseline`) | Optimized (`20261213-arxiv30-structure-optimized`) | 提升幅度 |
|---|---:|---:|---:|
| **Recall@8**（95% CI） | 78.21% (`[65.38%, 91.03%]`) | **91.03%** (`[84.62%, 97.44%]`) | **+12.82 pp** |
| **All-Evidence Recall@8** | 61.54% | **76.92%** | **+15.38 pp** |
| **MRR / nDCG@8** | 44.52% / 53.36% | **56.25% / 65.62%** | **+11.73 / +12.26 pp** |
| **multi_fragment（6 题）** | 44.45%（全证据 16.67%） | **88.89%**（全证据 **66.67%**） | **+44.44 pp**（全证据 **+50.00 pp**） |
| **coreference（3 题）** | 66.67%（全证据 33.33%） | **77.78%**（全证据 **66.67%**） | **+11.11 pp**（全证据 **+33.34 pp**） |
| **factual（7 题）** | 85.71% | **90.48%** | **+4.77 pp** |
| **table_numeric（6 题）/ figure_visual（4 题）** | 100.00% / 91.67% | **100.00% / 91.67%** | 保持稳定 |
| **Tool Accuracy / Refusal F1** | 100.00% / 40.00% | **100.00% / 40.00%** | 拒答阈值待结合真实 LLM 标定 |
| **离线平均检索耗时** | 14 ms | 36 ms | 多路子查询拆解的合理延迟权衡 |

> 在 `smoke20` 合成消融集上同时验证：移除 Rerank 后 Refusal F1 降至 `0%`；开启 Agentic 路由后 Tool Accuracy 由 `0%` 提升至 `100%`。

## 4. 全链路 Trace 监控与坏例回流

每次在线问答均会在 `qa_traces` 记录完整诊断快照，并通过以下接口与 `/admin/evals` 第二 Tab 展示：
- **KPI 汇总与列表**（`GET /api/admin/traces`）：查看请求总数、延迟分位、拒答率与模型分布。
- **单次链路钻取**（`GET /api/admin/traces/{message_id}/detail`）：
  - 细粒度瀑布耗时：`rewrite_ms`、`query_ms`、`embed_ms`、`search_ms`、`rerank_ms`、`agent_ms`、`ttft_ms`、`llm_ms`、`verify_ms`、`total_ms`；
  - 检索诊断：每条命中证据的 Dense / BM25 / RRF / Rerank 四路得分；
  - 决策与生成：Agent 工具调用轨迹、精读方法论、`thinking_text`、Prompt/Answer 预览与核验摘要。
- **一键转坏例**（`POST /api/admin/traces/{message_id}/promote-to-eval`）：将发现的问题问答直接追加至 `evals/datasets/badcases/items.jsonl`，供后续回归验证。

## 5. 统一解析器版面回归套件

为防止优化某类 PDF 解析逻辑时破坏其它版面，项目在 `backend/app/evals/parser_regression.py` 提供面向任意 `DocumentParser` 实现的 5 类合成版面回归门禁（CI 由 `tests/unit/test_parser_regression.py` 自动执行）：
1. `two_column_reading_order`：双栏阅读顺序还原（左栏优先于右栏）
2. `three_line_table`：学术三线表表头与核心数值完整保留
3. `figure_caption_binding`：图表区域与 `Figure 1:` 图注完整提取
4. `equation_preservation`：数学公式符号与参数定义保留
5. `header_footer_denoising`：跨页页眉页脚去噪与正文完整保留

## 6. 可核验性专项指标（拆分“答对”与“引对”）

在 RAGAS 与传统检索指标之外，`app/evals/metrics.py` 与 `app/evals/runner.py` 新增一组面向“可核验精读”的核心指标，并按题型分层报告：
- **`answer_f1` vs `citation_support_rate` & `answer_citation_gap`**：将答案正确性与引用支持度分开报告，显式暴露“答对了但引用错”的风险差值。
- **`citation_precision` / `citation_recall` / `citation_locate_rate`**：分别度量引用角标的支持精确率、对标准证据的覆盖召回率，以及在 PDF 页面的成功定位率。
- **成本与延迟分布**：统计 `avg_agent_steps`、`avg_agent_tokens`、`avg_latency_ms` 与 `p95_latency_ms`。

## 7. 无打扰数据飞轮与持续优化闭环

为了在不打扰用户正常阅读的前提下持续发现坏例并驱动迭代，系统构建了三段式数据飞轮：
1. **静默隐式信号采集（`POST /api/telemetry/events`）**：前端 `src/api/telemetry.ts` 以批量非阻塞方式上报隐私脱敏后的行为事件（如点击角标时的定位/核验状态、一键存为笔记、首次体验样例加载等），后端通过白名单严格剔除任何文本原文与 PII。
2. **自动坏例优先级分诊（`GET /api/admin/flywheel/overview`）**：后台实时聚合引用定位成功率、核验支持率、显式「标错」与隐式失败信号，自动按严重度排序产出待排查坏例候选池。
3. **一键收割入回归集（`POST /api/admin/flywheel/harvest`）**：将高频引用错误或显式标错记录一键去重写入本地 `evals/datasets/badcases/items.jsonl`，配合离线评测脚本形成“线上使用 → 静默发现 → 回归验证 → 发布提升”的正向飞轮。

## 8. 常用评测复现命令

```bash
cd backend

# 1. 离线快速结构检索评测（无需消耗 LLM Token）
uv run python -m app.evals.runner --dataset arxiv_bench30 --run-id arxiv30-structure-check

# 2. 真大模型 + 官方 RAGAS 四项评分（使用设置页默认供应商或 .env 中的 LLM 配置）
uv run python -m app.evals.runner --dataset arxiv_bench30 --run-id arxiv30-llm-ragas --use-llm --use-ragas

# 3. smoke20 CI 回归门禁 & 解析器版面回归门禁
uv run python -m app.evals.run --dataset smoke20 --config evals/configs/default.yaml --gate
uv run pytest tests/unit/test_parser_regression.py -q
```
