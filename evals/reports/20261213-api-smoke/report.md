# Evaluation Report: api-smoke

- **Dataset**: `smoke20` (20 items)
- **Git Commit**: `d4837be`
- **Config Hash**: `6f27ef29d3`

| Metric | Value | 95% Bootstrap CI |
|---|---:|---|
| Recall@8 (Fragment) | 0.8750 | [0.6875, 1.0000] |
| All-Evidence Recall@8 | 0.8750 | — |
| MRR | 0.6167 | — |
| nDCG@8 | 0.6819 | — |
| Answer F1 | 0.1187 | [0.0389, 0.2168] |
| Citation Precision | 0.4328 | [0.2313, 0.6500] |
| Refusal F1 | 0.6667 | — |
| Tool Accuracy | 1.0000 | — |
| Avg Latency | 1 ms | — |

## Per-Category Breakdown

| Category | Count | Recall@8 | All-Evidence Recall@8 | MRR |
|---|---:|---:|---:|---:|
| `cross_lingual` | 2 | 1.0000 | 1.0000 | 0.4166 |
| `factual` | 10 | 0.8000 | 0.8000 | 0.5033 |
| `multihop` | 1 | 1.0000 | 1.0000 | 1.0000 |
| `table_numeric` | 3 | 1.0000 | 1.0000 | 1.0000 |
