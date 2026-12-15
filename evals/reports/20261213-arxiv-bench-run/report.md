# Evaluation Report: arxiv-bench-run

- **Dataset**: `arxiv_bench30` (30 items)
- **Git Commit**: `d4837be`
- **Config Hash**: `faea2d38e3`

| Metric | Value | 95% Bootstrap CI |
|---|---:|---|
| Recall@8 (Fragment) | 0.9103 | [0.8462, 0.9744] |
| All-Evidence Recall@8 | 0.7692 | — |
| MRR | 0.5677 | — |
| nDCG@8 | 0.6605 | — |
| Answer F1 | 0.0612 | [0.0343, 0.0950] |
| Citation Precision | 0.4558 | [0.3853, 0.5359] |
| Refusal F1 | 0.3333 | — |
| Tool Accuracy | 1.0000 | — |
| Avg Latency | 265 ms | — |
| RAGAS Faithfulness | 0.8548 | — |
| RAGAS Answer Relevancy | 0.2125 | — |
| RAGAS Context Precision | 0.5667 | — |
| RAGAS Context Recall | 0.8 | — |

## Per-Category Breakdown

| Category | Count | Recall@8 | All-Evidence Recall@8 | MRR |
|---|---:|---:|---:|---:|
| `coreference` | 3 | 0.7778 | 0.6667 | 0.5278 |
| `factual` | 7 | 0.9048 | 0.7143 | 0.5762 |
| `figure_visual` | 4 | 0.9167 | 0.7500 | 0.7917 |
| `multi_fragment` | 6 | 0.8889 | 0.6667 | 0.4960 |
| `table_numeric` | 6 | 1.0000 | 1.0000 | 0.5000 |
