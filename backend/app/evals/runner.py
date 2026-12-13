"""Five-layer evaluation runner with caching, report generation, and `--gate` regression check."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.agent.graph import AgentRunner
from app.answering.postprocess import parse_answer_sentences
from app.answering.verifier import CitationVerifier
from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import PaperORM, UserORM
from app.db.session import build_engine
from app.domain.document import ParseOptions
from app.evals.metrics import bootstrap_ci, mrr_score, ndcg_at_k, recall_at_k, token_f1
from app.indexing.indexer import IndexingPipeline
from app.parsing.pipeline import ParsingPipeline
from app.retrieval.pipeline import RetrievalPipeline

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "pdfs"


def _git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=str(REPO_ROOT), text=True
        )
        return out.strip()
    except Exception:
        return "unknown"


def load_eval_config(config_path: Path) -> dict[str, Any]:
    if not config_path.exists():
        return {}
    return dict(yaml.safe_load(config_path.read_text(encoding="utf-8")) or {})


def run_evaluation(
    *,
    dataset: str,
    config: dict[str, Any],
    name: str = "run",
    write_report: bool = True,
) -> dict[str, Any]:
    ds_file = REPO_ROOT / "evals" / "datasets" / dataset / "items.jsonl"
    if not ds_file.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {ds_file}")

    items = [
        json.loads(line)
        for line in ds_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    with tempfile.TemporaryDirectory(prefix="paperlens-eval-") as tmp:
        tmp_path = Path(tmp)
        db_url = f"sqlite:///{tmp_path / 'eval.db'}"
        from sqlalchemy.orm import sessionmaker

        from app.db.base import Base

        engine = build_engine(db_url)
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

        eval_settings = Settings(
            app_env="test",
            app_embedded_worker=False,
            database_url=db_url,
            data_dir=tmp_path / "data",
            chunk_strategy=config.get("chunk_strategy", "structure"),
            sparse_mode=config.get("sparse_mode", "bm25"),
            rerank_provider=config.get("rerank_provider", "api"),
            order_repair=config.get("order_repair", "auto"),
            refusal_threshold=float(config.get("refusal_threshold", 0.35)),
            agent_default_mode=config.get("agent_mode", "auto"),
        )
        vstore = QdrantVectorStore(eval_settings, in_memory=True)
        parsing = ParsingPipeline(eval_settings)
        indexer = IndexingPipeline(eval_settings, vector_store=vstore)
        retrieval = RetrievalPipeline(eval_settings, vector_store=vstore)
        verifier = CitationVerifier(eval_settings)

        user_id = new_uuid7()
        pdf_to_paper: dict[str, str] = {}

        with session_factory() as db:
            db.add(
                UserORM(
                    id=user_id,
                    email="eval@paperlens.local",
                    password_hash="not-used",
                    display_name="EvalRunner",
                    role="admin",
                )
            )
            db.commit()

            # Parse & index unique PDFs once (cached per run)
            unique_pdfs = sorted({str(it["pdf"]) for it in items})
            for pdf_name in unique_pdfs:
                pdf_path = FIXTURES_DIR / pdf_name
                if not pdf_path.exists():
                    continue
                pid = new_uuid7()
                parsed = parsing.parse_pdf(
                    pid,
                    pdf_path,
                    options=ParseOptions(
                        tier=config.get("parser_tier", "standard"),
                        order_repair=eval_settings.order_repair,
                    ),
                    persist_artifacts=True,
                )
                paper = PaperORM(
                    id=pid,
                    user_id=user_id,
                    file_sha256=hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
                    filename=pdf_name,
                    storage_key=f"papers/{pid}/original.pdf",
                    size_bytes=pdf_path.stat().st_size,
                    page_count=len(parsed.pages),
                    status="ready",
                    title=parsed.metadata.title or pdf_name,
                    authors=parsed.metadata.authors,
                    year=parsed.metadata.year,
                    lang=parsed.metadata.lang,
                    keywords=parsed.metadata.keywords,
                    tags=[],
                )
                db.add(paper)
                db.commit()
                indexer.index_document(
                    db,
                    user_id=user_id,
                    doc=parsed,
                    include_context_header=bool(config.get("include_context_header", True)),
                )
                pdf_to_paper[pdf_name] = pid

            # Evaluate each item
            recalls: list[float] = []
            mrrs: list[float] = []
            ndcgs: list[float] = []
            f1s: list[float] = []
            cit_precs: list[float] = []
            latencies: list[int] = []
            tp_ref, fp_ref, fn_ref = 0, 0, 0
            tool_hits: list[float] = []
            detailed_items: list[dict[str, Any]] = []

            for it in items:
                t0 = time.perf_counter()
                pid = pdf_to_paper.get(str(it["pdf"]))
                if not pid:
                    continue
                q = str(it["question"])
                answerable = bool(it.get("answerable", True))
                gold_ev = str(it.get("gold_evidence", ""))
                gold_ans = str(it.get("gold_answer", ""))

                agent_mode = config.get("agent_mode", "auto")
                runner = AgentRunner(db=db, settings=eval_settings, retrieval=retrieval)
                agent_res = runner.run(
                    user_id=user_id, question=q, paper_ids=[pid], requested_mode=agent_mode
                )
                if agent_res.mode == "agentic":
                    evs = agent_res.evidences
                    max_sc = agent_res.max_score
                    used_tools = [s.tool_name for s in agent_res.steps]
                else:
                    r_res = retrieval.retrieve(db, user_id=user_id, query=q, paper_ids=[pid])
                    evs = r_res.evidences
                    max_sc = r_res.max_score
                    used_tools = []

                refused = eval_settings.rerank_provider != "none" and (
                    not evs or max_sc < eval_settings.refusal_threshold
                )
                if not answerable:
                    if refused:
                        tp_ref += 1
                    else:
                        fn_ref += 1
                else:
                    if refused:
                        fp_ref += 1
                    texts = [e.chunk.text for e in evs]
                    r8 = recall_at_k(texts, gold_ev, k=8)
                    mrr = mrr_score(texts, gold_ev)
                    ndcg = ndcg_at_k(texts, gold_ev, k=8)
                    recalls.append(r8)
                    mrrs.append(mrr)
                    ndcgs.append(ndcg)

                    pred_text = (
                        f"根据文献记录：{evs[0].chunk.text[:220]} [1]。"
                        if evs and not refused
                        else ""
                    )
                    f1 = token_f1(pred_text, gold_ans)
                    f1s.append(f1)

                    _, sents, _ = parse_answer_sentences(pred_text, {e.evidence_id for e in evs})
                    verdicts = verifier.verify_sentences(sents, evs)
                    sup = sum(1 for v in verdicts if v.label in ("supported", "partial"))
                    c_prec = sup / max(1, len(verdicts)) if verdicts else 0.0
                    cit_precs.append(c_prec)

                    exp_tools = it.get("expected_tools") or []
                    if exp_tools:
                        hit = sum(1 for t in exp_tools if t in used_tools) / len(exp_tools)
                        tool_hits.append(hit)

                lat_ms = int((time.perf_counter() - t0) * 1000)
                latencies.append(lat_ms)
                detailed_items.append(
                    {
                        "item_id": it["id"],
                        "type": it.get("type", "factual"),
                        "question": q,
                        "answerable": answerable,
                        "refused": refused,
                        "max_score": max_sc,
                        "used_tools": used_tools,
                        "latency_ms": lat_ms,
                    }
                )

        engine.dispose()

    ref_prec = tp_ref / max(1, tp_ref + fp_ref)
    ref_rec = tp_ref / max(1, tp_ref + fn_ref)
    ref_f1 = round(2 * ref_prec * ref_rec / max(1e-9, ref_prec + ref_rec), 4)

    r8_mean, r8_lo, r8_hi = bootstrap_ci(recalls)
    mrr_mean, _, _ = bootstrap_ci(mrrs)
    ndcg_mean, _, _ = bootstrap_ci(ndcgs)
    f1_mean, f1_lo, f1_hi = bootstrap_ci(f1s)
    cp_mean, cp_lo, cp_hi = bootstrap_ci(cit_precs)

    cfg_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:10]
    metrics = {
        "recall_at_8": r8_mean,
        "recall_at_8_ci": [r8_lo, r8_hi],
        "mrr": mrr_mean,
        "ndcg_at_8": ndcg_mean,
        "answer_f1": f1_mean,
        "answer_f1_ci": [f1_lo, f1_hi],
        "citation_precision": cp_mean,
        "citation_precision_ci": [cp_lo, cp_hi],
        "refusal_f1": ref_f1,
        "tool_accuracy": round(sum(tool_hits) / len(tool_hits), 4) if tool_hits else 1.0,
        "avg_latency_ms": int(sum(latencies) / max(1, len(latencies))),
        "item_count": len(detailed_items),
        "_raw_recalls": recalls,
        "_raw_f1s": f1s,
    }

    report_rel: str | None = None
    if write_report:
        date_tag = datetime.now(UTC).strftime("%Y%m%d")
        rep_dir = REPO_ROOT / "evals" / "reports" / f"{date_tag}-{name}"
        rep_dir.mkdir(parents=True, exist_ok=True)
        (rep_dir / "metrics.json").write_text(
            json.dumps(
                {k: v for k, v in metrics.items() if not k.startswith("_")},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        (rep_dir / "items.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in detailed_items) + "\n",
            encoding="utf-8",
        )
        md = f"""# Evaluation Report: {name}

- **Dataset**: `{dataset}` ({len(detailed_items)} items)
- **Git Commit**: `{_git_commit()}`
- **Config Hash**: `{cfg_hash}`

| Metric | Value | 95% Bootstrap CI |
|---|---:|---|
| Recall@8 | {r8_mean:.4f} | [{r8_lo:.4f}, {r8_hi:.4f}] |
| MRR | {mrr_mean:.4f} | — |
| nDCG@8 | {ndcg_mean:.4f} | — |
| Answer F1 | {f1_mean:.4f} | [{f1_lo:.4f}, {f1_hi:.4f}] |
| Citation Precision | {cp_mean:.4f} | [{cp_lo:.4f}, {cp_hi:.4f}] |
| Refusal F1 | {ref_f1:.4f} | — |
| Tool Accuracy | {metrics["tool_accuracy"]:.4f} | — |
| Avg Latency | {metrics["avg_latency_ms"]} ms | — |
"""
        (rep_dir / "report.md").write_text(md, encoding="utf-8")
        report_rel = str(rep_dir.relative_to(REPO_ROOT))

    return {
        "name": name,
        "dataset": dataset,
        "config": config,
        "config_hash": cfg_hash,
        "git_commit": _git_commit(),
        "metrics": {k: v for k, v in metrics.items() if not k.startswith("_")},
        "raw_series": {"recalls": recalls, "f1s": f1s},
        "items": detailed_items,
        "report_path": report_rel,
    }
