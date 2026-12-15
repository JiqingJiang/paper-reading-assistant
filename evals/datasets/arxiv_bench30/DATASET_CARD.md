# `arxiv_bench30` — 开源学术文献多维度评测基准

本数据集完全基于 3 篇公开开源的 arXiv 论文构建（不含任何私人文献），用于对 PaperLens 进行检索、多跳推理、图表/表格解析、多轮指代消解、拒答边界以及官方 **RAGAS**（Faithfulness / Answer Relevancy / Context Precision / Context Recall）端到端评测。

## 开源论文来源

1. **Attention Is All You Need** (`arXiv:1706.03762`, Vaswani et al., 2017) — `pdfs/1706.03762_attention.pdf`
2. **Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks** (`arXiv:2005.11401`, Lewis et al., 2020) — `pdfs/2005.11401_rag.pdf`
3. **LoRA: Low-Rank Adaptation of Large Language Models** (`arXiv:2106.09685`, Hu et al., 2021) — `pdfs/2106.09685_lora.pdf`

## 题型分布（共 30 题，每篇论文 10 题）

| 题型 (`type`) | 数量 | 考察目标 |
| :--- | ---: | :--- |
| `factual` | 7 | 精确事实定位、公式与超参抽取、中问英跨语言检索 |
| `table_numeric` | 6 | 表格数值提取、跨方法指标对比与差值计算 |
| `figure_visual` | 4 | 图表结构、架构图与实验曲线趋势理解 |
| `coreference` | 3 | 带多轮对话历史 (`history`) 的指代消解与查询改写 |
| `multi_fragment` | 6 | 需同时综合方法片段 + 实验表 + 参考文献的多证据推理 |
| `unanswerable` | 4 | 论文未涉及的模型/数据集诱导提问，考察低分与模型拒答 |

## 标注字段

- `gold_evidences`: 必中依据关键词列表（`multi_fragment` 题要求同时覆盖多个分散片段，用于计算 **All-Evidence Recall@8**）
- `history`: 多轮指代题的前序对话记录
- `expected_tools`: 预期 Agent 触发的工具名列表
