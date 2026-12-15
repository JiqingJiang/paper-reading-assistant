# 评测目录（Evals）

本目录存放评测配置、公开评测数据集元数据与离线评测报告。完整评测体系与实测结果见 [docs/evaluation-and-observability.md](../docs/evaluation-and-observability.md) 与 [specs/09-evaluation.md](../specs/09-evaluation.md)。

## 目录结构

- `datasets/<name>/`：数据集 `items.jsonl` 与 `DATASET_CARD.md`（第三方公开 PDF 下载至 `pdfs/`，私人坏例存放于 `badcases/`，两者均已加入 `.gitignore`，严禁提交入库）
- `configs/`：默认配置（`default.yaml`）与消融实验配置（`ablation_matrix.yaml`）
- `baseline/`：`smoke20.json` 等 CI 回归门禁基线
- `reports/<YYYYMMDD>-<name>/`：公开基准评测生成的 `report.md`、`metrics.json`、`items.jsonl`
- `ANNOTATION_GUIDE.md`：评测集人工标注与一致性规范

## 常用评测命令

```bash
cd backend

# 1. 离线快速结构检索评测（arxiv_bench30，3 篇公开 arXiv 论文 30 题）
uv run python -m app.evals.runner --dataset arxiv_bench30 --run-id arxiv30-structure-check

# 2. 真大模型 + 官方 RAGAS 四项端到端评测
uv run python -m app.evals.runner --dataset arxiv_bench30 --run-id arxiv30-llm-ragas --use-llm --use-ragas

# 3. smoke20 快速回归门禁
uv run python -m app.evals.run --dataset smoke20 --config evals/configs/default.yaml --gate

# 4. 消融实验矩阵
uv run python -m app.evals.ablation --spec evals/configs/ablation_matrix.yaml
```
