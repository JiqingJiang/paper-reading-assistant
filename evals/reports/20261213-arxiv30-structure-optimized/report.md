# Evaluation Report: arxiv30-structure-optimized

- **Dataset**: `arxiv_bench30` (30 items)
- **Git Commit**: `d4837be`
- **Config Hash**: `f5dee7ae4c`

| Metric | Value | 95% Bootstrap CI |
|---|---:|---|
| Recall@8 (Fragment) | 0.9103 | [0.8462, 0.9744] |
| All-Evidence Recall@8 | 0.7692 | — |
| MRR | 0.5625 | — |
| nDCG@8 | 0.6562 | — |
| Answer F1 | 0.0686 | [0.0409, 0.1035] |
| Citation Precision | 0.4603 | [0.3968, 0.5359] |
| Refusal F1 | 0.4000 | — |
| Tool Accuracy | 1.0000 | — |
| Avg Latency | 36 ms | — |

## Per-Category Breakdown

| Category | Count | Recall@8 | All-Evidence Recall@8 | MRR |
|---|---:|---:|---:|---:|
| `coreference` | 3 | 0.7778 | 0.6667 | 0.4833 |
| `factual` | 7 | 0.9048 | 0.7143 | 0.5762 |
| `figure_visual` | 4 | 0.9167 | 0.7500 | 0.7917 |
| `multi_fragment` | 6 | 0.8889 | 0.6667 | 0.4960 |
| `table_numeric` | 6 | 1.0000 | 1.0000 | 0.5000 |
