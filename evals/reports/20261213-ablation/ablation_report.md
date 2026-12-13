# Ablation Study Report (smoke20)

| Experiment | Recall@8 | MRR | Answer F1 | Citation Prec | Refusal F1 | Tool Acc | Avg Latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| E-C1-fixed (Chunking: fixed (baseline)) | 1.0000 | 1.0000 | 0.1161 | 0.3510 | 0.8000 | 1.0000 | 1 ms |
| E-C1-structure (Chunking: structure (default)) | 0.8750 | 0.6167 | 0.1187 | 0.4328 | 0.6667 | 1.0000 | 1 ms |
| E-R2-no-rerank (Retrieval: no rerank) | 0.8750 | 0.6167 | 0.1282 | 0.5703 | 0.0000 | 1.0000 | 1 ms |
| E-A1-fast-rag (Paradigm: Fast RAG) | 0.8750 | 0.6167 | 0.1187 | 0.4328 | 0.6667 | 0.0000 | 1 ms |
| E-A1-agentic (Paradigm: Agentic RAG (LangGraph)) | 0.8750 | 0.6167 | 0.1187 | 0.4328 | 0.6667 | 1.0000 | 3 ms |

- Paired bootstrap p-value (E-C1-fixed vs E-C1-structure Recall@8): **p = 0.2707**
