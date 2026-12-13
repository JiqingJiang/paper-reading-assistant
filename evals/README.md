# 评测目录（Evals）

本目录存放评测配置、数据集元数据/下载脚本与入库的评测报告。完整评测设计见 [specs/09-evaluation.md](../specs/09-evaluation.md)。

## 目录结构（M5 落齐）
- `datasets/<name>/`：数据集 JSONL 与 `DATASET_CARD.md`（第三方 PDF 由下载脚本拉取至 `pdfs/`，已加入 `.gitignore`，不入库）
- `configs/`：默认配置、消融实验 YAML 配置
- `baseline/`：`smoke20.json` 等门禁基线
- `reports/<YYYYMMDD>-<name>/`：每次评测生成的 `report.md`、`metrics.json`、`items.jsonl`（**必须入库留痕**）
- `ANNOTATION_GUIDE.md`：自建评测集的人工标注与一致性规范

## 常用命令（M5 实现后）
```bash
# 快速回归门禁（≤ 5 分钟）
uv run python -m app.evals.run --dataset smoke20 --config evals/configs/default.yaml --gate

# 运行全量评测
uv run python -m app.evals.run --dataset qasper_dev200 --config evals/configs/default.yaml --name m5-baseline

# 运行消融实验
uv run python -m app.evals.ablation --spec evals/configs/ablation_retrieval.yaml
```
