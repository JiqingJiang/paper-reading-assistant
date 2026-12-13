"""CLI entry point: `uv run python -m app.evals.run --dataset smoke20 --config ... --gate`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.evals.runner import REPO_ROOT, load_eval_config, run_evaluation

CORE_GATE_METRICS = ("recall_at_8", "answer_f1", "citation_precision", "refusal_f1")


def main() -> int:
    parser = argparse.ArgumentParser(description="PaperLens Five-Layer Evaluation CLI")
    parser.add_argument("--dataset", default="smoke20")
    parser.add_argument("--config", default="evals/configs/default.yaml")
    parser.add_argument("--name", default="smoke20")
    parser.add_argument("--gate", action="store_true", help="Fail if core metrics regress > 3pp")
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args()

    cfg_path = Path(args.config)
    if not cfg_path.is_absolute():
        cfg_path = REPO_ROOT / cfg_path
    cfg = load_eval_config(cfg_path)

    res = run_evaluation(dataset=args.dataset, config=cfg, name=args.name, write_report=True)
    metrics = res["metrics"]
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    print(f"Report saved to: {res['report_path']}")

    baseline_path = REPO_ROOT / "evals" / "baseline" / f"{args.dataset}.json"
    if args.update_baseline or not baseline_path.exists():
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(
            json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"Updated baseline: {baseline_path}")

    if args.gate:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        regressions: list[str] = []
        for k in CORE_GATE_METRICS:
            base_v = float(baseline.get(k, 0.0))
            curr_v = float(metrics.get(k, 0.0))
            if base_v - curr_v > 0.03:
                regressions.append(f"{k}: baseline={base_v:.4f} -> current={curr_v:.4f}")
        if regressions:
            print("EVAL GATE FAILED (regression > 3pp):", file=sys.stderr)
            for r in regressions:
                print(f"  - {r}", file=sys.stderr)
            return 1
        print("EVAL GATE PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
