# Evaluation Report: arxiv30-structure-baseline

- **Dataset**: `arxiv_bench30` (30 items)
- **Git Commit**: `bc579bb`
- **Config Hash**: `f5dee7ae4c`

| Metric | Value | 95% Bootstrap CI |
|---|---:|---|
| Recall@8 (Fragment) | 0.7821 | [0.6538, 0.9103] |
| All-Evidence Recall@8 | 0.6154 | — |
| MRR | 0.4452 | — |
| nDCG@8 | 0.5336 | — |
| Answer F1 | 0.0463 | [0.0293, 0.0680] |
| Citation Precision | 0.4833 | [0.4205, 0.5571] |
| Refusal F1 | 0.4000 | — |
| Tool Accuracy | 1.0000 | — |
| Avg Latency | 14 ms | — |

## Per-Category Breakdown

| Category | Count | Recall@8 | All-Evidence Recall@8 | MRR |
|---|---:|---:|---:|---:|
| `coreference` | 3 | 0.6667 | 0.3333 | 0.2810 |
| `factual` | 7 | 0.8571 | 0.7143 | 0.4095 |
| `figure_visual` | 4 | 0.9167 | 0.7500 | 0.7917 |
| `multi_fragment` | 6 | 0.4445 | 0.1667 | 0.2000 |
| `table_numeric` | 6 | 1.0000 | 1.0000 | 0.5833 |
