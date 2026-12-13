"""CLI entry point: `uv run python -m app.evals.ablation --spec evals/configs/ablation_matrix.yaml`."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import yaml

from app.evals.metrics import paired_bootstrap_pvalue
from app.evals.runner import REPO_ROOT, load_eval_config, run_evaluation


def main() -> int:
    parser = argparse.ArgumentParser(description="Run PaperLens Ablation Matrix")
    parser.add_argument("--spec", default="evals/configs/ablation_matrix.yaml")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.is_absolute():
        spec_path = REPO_ROOT / spec_path
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    dataset = spec.get("dataset", "smoke20")
    base_cfg = load_eval_config(REPO_ROOT / "evals" / "configs" / "default.yaml")

    results = []
    for exp in spec.get("experiments", []):
        cfg = {**base_cfg, **(exp.get("overrides") or {})}
        res = run_evaluation(
            dataset=dataset,
            config=cfg,
            name=exp["id"],
            write_report=False,
        )
        results.append((exp, res))

    date_tag = datetime.now(UTC).strftime("%Y%m%d")
    out_dir = REPO_ROOT / "evals" / "reports" / f"{date_tag}-ablation"
    out_dir.mkdir(parents=True, exist_ok=True)

    lines = [
        f"# Ablation Study Report ({dataset})",
        "",
        "| Experiment | Recall@8 | MRR | Answer F1 | Citation Prec | Refusal F1 | Tool Acc | Avg Latency |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for exp, res in results:
        m = res["metrics"]
        lines.append(
            f"| {exp['id']} ({exp['label']}) | {m['recall_at_8']:.4f} | {m['mrr']:.4f} | "
            f"{m['answer_f1']:.4f} | {m['citation_precision']:.4f} | {m['refusal_f1']:.4f} | "
            f"{m['tool_accuracy']:.4f} | {m['avg_latency_ms']} ms |"
        )

    if len(results) >= 2:
        p_val = paired_bootstrap_pvalue(
            results[0][1]["raw_series"]["recalls"],
            results[1][1]["raw_series"]["recalls"],
        )
        lines.extend(
            [
                "",
                f"- Paired bootstrap p-value ({results[0][0]['id']} vs {results[1][0]['id']} Recall@8): **p = {p_val:.4f}**",
            ]
        )

    report_file = out_dir / "ablation_report.md"
    report_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Ablation report saved to {report_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
