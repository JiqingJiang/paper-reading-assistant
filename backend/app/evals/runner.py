"""Five-layer evaluation runner with multi-evidence recall, category breakdown, and official RAGAS support."""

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

from app.adapters.llm.client import LLMClient
from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.agent.graph import AgentRunner
from app.answering.context_manager import rewrite_followup_query
from app.answering.postprocess import parse_answer_sentences
from app.answering.verifier import CitationVerifier
from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import PaperORM, UserORM
from app.db.session import build_engine
from app.domain.document import ParseOptions
from app.evals.metrics import (
    answer_citation_gap,
    bootstrap_ci,
    citation_locate_rate,
    citation_precision_score,
    citation_recall_score,
    mrr_score,
    ndcg_at_k,
    recall_at_k,
    token_f1,
)
from app.evals.ragas_eval import run_ragas_evaluation
from app.indexing.indexer import IndexingPipeline
from app.parsing.pipeline import ParsingPipeline
from app.prompts.loader import load_prompt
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


def _resolve_pdf_path(dataset: str, pdf_name: str) -> Path | None:
    ds_pdf = REPO_ROOT / "evals" / "datasets" / dataset / "pdfs" / pdf_name
    if ds_pdf.exists():
        return ds_pdf
    fix_pdf = FIXTURES_DIR / pdf_name
    if fix_pdf.exists():
        return fix_pdf
    return None


def _multi_evidence_recall(
    texts: list[str], gold_evidences: list[str], k: int = 8
) -> tuple[float, float]:
    """Return (fragment_recall, all_evidence_hit) over top-k texts."""
    clean = [g.strip() for g in gold_evidences if g and g.strip()]
    if not clean:
        return 1.0, 1.0
    hits = [recall_at_k(texts, g, k=k) for g in clean]
    frag_recall = sum(hits) / len(hits)
    all_hit = 1.0 if all(h >= 1.0 for h in hits) else 0.0
    return round(frag_recall, 4), all_hit


def run_evaluation(
    *,
    dataset: str,
    config: dict[str, Any],
    name: str = "run",
    write_report: bool = True,
    llm_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    ds_file = REPO_ROOT / "evals" / "datasets" / dataset / "items.jsonl"
    if not ds_file.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {ds_file}")

    items = [
        json.loads(line)
        for line in ds_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    use_llm = bool(config.get("use_llm", False))
    use_ragas = bool(config.get("use_ragas", False))

    with tempfile.TemporaryDirectory(prefix="paperlens-eval-") as tmp:
        tmp_path = Path(tmp)
        db_url = f"sqlite:///{tmp_path / 'eval.db'}"
        from sqlalchemy.orm import sessionmaker

        from app.db.base import Base

        engine = build_engine(db_url)
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

        settings_kwargs: dict[str, Any] = {
            "app_env": "test",
            "app_embedded_worker": False,
            "database_url": db_url,
            "data_dir": tmp_path / "data",
            "chunk_strategy": config.get("chunk_strategy", "structure"),
            "sparse_mode": config.get("sparse_mode", "bm25"),
            "rerank_provider": config.get("rerank_provider", "api"),
            "order_repair": config.get("order_repair", "auto"),
            "refusal_threshold": float(config.get("refusal_threshold", 0.35)),
            "agent_default_mode": config.get("agent_mode", "auto"),
        }
        if llm_overrides:
            if llm_overrides.get("llm_base_url"):
                settings_kwargs["llm_base_url"] = llm_overrides["llm_base_url"]
            if llm_overrides.get("llm_api_key"):
                settings_kwargs["llm_api_key"] = llm_overrides["llm_api_key"]
            if llm_overrides.get("llm_model"):
                settings_kwargs["llm_model"] = llm_overrides["llm_model"]

        eval_settings = Settings(**settings_kwargs)
        vstore = QdrantVectorStore(eval_settings, in_memory=True)
        parsing = ParsingPipeline(eval_settings)
        indexer = IndexingPipeline(eval_settings, vector_store=vstore)
        llm_client = LLMClient(eval_settings)
        retrieval = RetrievalPipeline(eval_settings, vector_store=vstore, llm_client=llm_client)
        verifier = CitationVerifier(eval_settings, llm_client=llm_client)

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

            # Parse & index unique PDFs once per run
            unique_pdfs = sorted({str(it["pdf"]) for it in items})
            for pdf_name in unique_pdfs:
                pdf_path = _resolve_pdf_path(dataset, pdf_name)
                if pdf_path is None:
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

            recalls: list[float] = []
            all_ev_recalls: list[float] = []
            mrrs: list[float] = []
            ndcgs: list[float] = []
            f1s: list[float] = []
            cit_precs: list[float] = []
            cit_recalls: list[float] = []
            cit_supports: list[float] = []
            cit_locates: list[float] = []
            agent_steps_list: list[int] = []
            agent_tokens_list: list[int] = []
            latencies: list[int] = []
            tp_ref, fp_ref, fn_ref = 0, 0, 0
            tool_hits: list[float] = []
            detailed_items: list[dict[str, Any]] = []
            ragas_samples: list[dict[str, Any]] = []
            category_buckets: dict[str, dict[str, list[float]]] = {}

            sys_prompt, _ = load_prompt("answer_system", "v2")

            for it in items:
                t0 = time.perf_counter()
                pid = pdf_to_paper.get(str(it["pdf"]))
                if not pid:
                    continue
                q = str(it["question"])
                q_type = str(it.get("type", "factual"))
                answerable = bool(it.get("answerable", True))
                history = list(it.get("history") or [])
                gold_ev_list = list(it.get("gold_evidences") or [])
                if not gold_ev_list and it.get("gold_evidence"):
                    gold_ev_list = [str(it["gold_evidence"])]
                gold_ans = str(it.get("gold_answer", ""))

                # Handle multi-turn coreference resolution
                standalone_q = q
                if history:
                    if use_llm and llm_client.is_configured:
                        standalone_q = rewrite_followup_query(q, history, "", llm_client)
                    else:
                        prev_ctx = " ".join(str(m.get("content", ""))[:120] for m in history[-2:])
                        standalone_q = f"{prev_ctx} {q}".strip()

                agent_mode = config.get("agent_mode", "auto")
                runner = AgentRunner(db=db, settings=eval_settings, retrieval=retrieval)
                agent_res = runner.run(
                    user_id=user_id,
                    question=standalone_q,
                    paper_ids=[pid],
                    requested_mode=agent_mode,
                )
                if agent_res.mode == "agentic":
                    evs = agent_res.evidences
                    max_sc = agent_res.max_score
                    rerank_src = agent_res.rerank_source
                    used_tools = [s.tool_name for s in agent_res.steps]
                    extra_obs = agent_res.extra_observations
                    step_cnt = len(agent_res.steps)
                    tok_used = agent_res.tokens_used
                else:
                    r_res = retrieval.retrieve(
                        db,
                        user_id=user_id,
                        query=standalone_q,
                        paper_ids=[pid],
                        history=history,
                        skip_rewrite=True,
                    )
                    evs = r_res.evidences
                    max_sc = r_res.max_score
                    rerank_src = r_res.rerank_source
                    used_tools = []
                    extra_obs = []
                    step_cnt = 0
                    tok_used = 0

                agent_steps_list.append(step_cnt)
                agent_tokens_list.append(tok_used)

                if use_llm and llm_client.is_configured:
                    online_floor = min(0.05, eval_settings.refusal_threshold)
                    low_score_refused = rerank_src == "api" and max_sc < online_floor
                else:
                    low_score_refused = max_sc < eval_settings.refusal_threshold

                refused = eval_settings.rerank_provider != "none" and (
                    not evs or low_score_refused
                )

                pred_text = ""
                r8 = 0.0
                all_r8 = 0.0
                mrr = 0.0
                ndcg = 0.0
                f1 = 0.0
                c_prec = 0.0
                c_rec = 0.0
                c_sup = 0.0
                c_loc = 0.0

                if not refused and evs:
                    if use_llm and llm_client.is_configured:
                        ev_lines = [
                            f"[{e.evidence_id}] ({e.paper_short}, p.{e.chunk.page_start + 1})\n{e.chunk.text}"
                            for e in evs[:8]
                        ]
                        extra_txt = (
                            "\n\n<TOOL_AUXILIARY_DATA>\n"
                            + "\n".join(extra_obs)
                            + "\n</TOOL_AUXILIARY_DATA>"
                            if extra_obs
                            else ""
                        )
                        user_p = (
                            "<EVIDENCE>\n"
                            + "\n\n".join(ev_lines)
                            + "\n</EVIDENCE>"
                            + extra_txt
                            + f"\n\n用户问题：{standalone_q}"
                        )
                        try:
                            raw_ans, _ = llm_client.chat_completion(
                                [
                                    {"role": "system", "content": sys_prompt},
                                    {"role": "user", "content": user_p},
                                ],
                                max_tokens=512,
                                temperature=0.0,
                            )
                            pred_text = raw_ans.strip()
                            if pred_text.startswith("<<NO_ANSWER>>"):
                                refused = True
                                pred_text = ""
                        except Exception:
                            pred_text = f"根据文献记录：{evs[0].chunk.text[:220]} [1]。"
                    else:
                        pred_text = f"根据文献记录：{evs[0].chunk.text[:220]} [1]。"

                if not answerable:
                    if refused:
                        tp_ref += 1
                    else:
                        fn_ref += 1
                else:
                    if refused:
                        fp_ref += 1
                    texts = [e.chunk.text for e in evs]
                    r8, all_r8 = _multi_evidence_recall(texts, gold_ev_list, k=8)
                    primary_ev = gold_ev_list[0] if gold_ev_list else ""
                    mrr = mrr_score(texts, primary_ev)
                    ndcg = ndcg_at_k(texts, primary_ev, k=8)
                    recalls.append(r8)
                    all_ev_recalls.append(all_r8)
                    mrrs.append(mrr)
                    ndcgs.append(ndcg)

                    f1 = token_f1(pred_text, gold_ans)
                    f1s.append(f1)

                    _, sents, _ = parse_answer_sentences(pred_text, {e.evidence_id for e in evs})
                    verdicts = verifier.verify_sentences(sents, evs)
                    sup = sum(1 for v in verdicts if v.label in ("supported", "partial"))
                    c_sup = round(sup / max(1, len(verdicts)), 4) if verdicts else 0.0
                    cit_supports.append(c_sup)

                    cited_ids = [cid for s in sents for cid in s.citation_ids]
                    supported_ev_ids: set[int] = set()
                    for s, v in zip(sents, verdicts, strict=False):
                        if v.label in ("supported", "partial"):
                            supported_ev_ids.update(s.citation_ids)
                    c_prec = citation_precision_score(cited_ids, supported_ev_ids)
                    cit_precs.append(c_prec)

                    ev_by_id = {e.evidence_id: e for e in evs}
                    cited_texts = [ev_by_id[cid].chunk.text for cid in set(cited_ids) if cid in ev_by_id]
                    c_rec = citation_recall_score(cited_texts, gold_ev_list)
                    cit_recalls.append(c_rec)

                    locate_statuses = [
                        "located" if ev_by_id[cid].chunk.spans else "unlocated"
                        for cid in set(cited_ids)
                        if cid in ev_by_id
                    ]
                    c_loc = citation_locate_rate(locate_statuses)
                    cit_locates.append(c_loc)

                    exp_tools = it.get("expected_tools") or []
                    if exp_tools:
                        hit = sum(1 for t in exp_tools if t in used_tools) / len(exp_tools)
                        tool_hits.append(hit)

                    bucket = category_buckets.setdefault(
                        q_type,
                        {
                            "recall": [],
                            "all_recall": [],
                            "mrr": [],
                            "f1": [],
                            "cit_support": [],
                            "cit_recall": [],
                            "cit_locate": [],
                        },
                    )
                    bucket["recall"].append(r8)
                    bucket["all_recall"].append(all_r8)
                    bucket["mrr"].append(mrr)
                    bucket["f1"].append(f1)
                    bucket["cit_support"].append(c_sup)
                    bucket["cit_recall"].append(c_rec)
                    bucket["cit_locate"].append(c_loc)

                    if use_ragas and pred_text and evs:
                        ragas_samples.append(
                            {
                                "item_id": it["id"],
                                "user_input": standalone_q,
                                "response": pred_text,
                                "retrieved_contexts": [e.chunk.text for e in evs[:6]],
                                "reference": gold_ans,
                            }
                        )

                lat_ms = int((time.perf_counter() - t0) * 1000)
                latencies.append(lat_ms)
                detailed_items.append(
                    {
                        "item_id": it["id"],
                        "type": q_type,
                        "question": q,
                        "standalone_query": standalone_q if standalone_q != q else None,
                        "answerable": answerable,
                        "refused": refused,
                        "max_score": max_sc,
                        "recall_at_8": r8 if answerable else None,
                        "all_evidence_recall": all_r8 if answerable else None,
                        "mrr": mrr if answerable else None,
                        "answer_f1": f1 if answerable else None,
                        "citation_support_rate": c_sup if answerable else None,
                        "citation_precision": c_prec if answerable else None,
                        "citation_recall": c_rec if answerable else None,
                        "citation_locate_rate": c_loc if answerable else None,
                        "agent_steps": step_cnt,
                        "agent_tokens_used": tok_used,
                        "used_tools": used_tools,
                        "pred_answer": pred_text[:600],
                        "gold_answer": gold_ans[:400],
                        "retrieved_preview": [
                            {
                                "paper": e.paper_short,
                                "page": e.chunk.page_start + 1,
                                "score": round(e.rerank_score, 3),
                                "snippet": e.chunk.text[:160],
                            }
                            for e in evs[:4]
                        ],
                        "latency_ms": lat_ms,
                    }
                )

        engine.dispose()

    # Optional official RAGAS scoring
    ragas_result: dict[str, Any] = {"enabled": False, "summary": {}, "per_item": {}}
    if use_ragas and ragas_samples:
        ragas_result = run_ragas_evaluation(
            ragas_samples,
            settings=eval_settings,
            llm_model=(llm_overrides or {}).get("llm_model"),
            llm_base_url=(llm_overrides or {}).get("llm_base_url"),
            llm_api_key=(llm_overrides or {}).get("llm_api_key"),
        )
        if ragas_result.get("enabled"):
            per_item_ragas = ragas_result.get("per_item") or {}
            for row in detailed_items:
                rs = per_item_ragas.get(str(row["item_id"]))
                if rs:
                    row["ragas"] = rs

    ref_prec = tp_ref / max(1, tp_ref + fp_ref)
    ref_rec = tp_ref / max(1, tp_ref + fn_ref)
    ref_f1 = round(2 * ref_prec * ref_rec / max(1e-9, ref_prec + ref_rec), 4)

    r8_mean, r8_lo, r8_hi = bootstrap_ci(recalls)
    all_r8_mean, _, _ = bootstrap_ci(all_ev_recalls)
    mrr_mean, _, _ = bootstrap_ci(mrrs)
    ndcg_mean, _, _ = bootstrap_ci(ndcgs)
    f1_mean, f1_lo, f1_hi = bootstrap_ci(f1s)
    cp_mean, cp_lo, cp_hi = bootstrap_ci(cit_precs)
    cr_mean, _, _ = bootstrap_ci(cit_recalls)
    cs_mean, _, _ = bootstrap_ci(cit_supports)
    cl_mean, _, _ = bootstrap_ci(cit_locates)
    gap_val = answer_citation_gap(f1_mean, cs_mean)
    sorted_lat = sorted(latencies)
    p95_lat = sorted_lat[int(0.95 * (len(sorted_lat) - 1))] if sorted_lat else 0

    by_category = {
        cat: {
            "count": len(vals["recall"]),
            "recall_at_8": round(sum(vals["recall"]) / max(1, len(vals["recall"])), 4),
            "all_evidence_recall": round(
                sum(vals["all_recall"]) / max(1, len(vals["all_recall"])), 4
            ),
            "mrr": round(sum(vals["mrr"]) / max(1, len(vals["mrr"])), 4),
            "answer_f1": round(sum(vals["f1"]) / max(1, len(vals["f1"])), 4),
            "citation_support_rate": round(
                sum(vals["cit_support"]) / max(1, len(vals["cit_support"])), 4
            ),
            "citation_recall": round(
                sum(vals["cit_recall"]) / max(1, len(vals["cit_recall"])), 4
            ),
            "citation_locate_rate": round(
                sum(vals["cit_locate"]) / max(1, len(vals["cit_locate"])), 4
            ),
        }
        for cat, vals in sorted(category_buckets.items())
    }

    cfg_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:10]
    ragas_summary = ragas_result.get("summary") or {}
    metrics: dict[str, Any] = {
        "recall_at_8": r8_mean,
        "recall_at_8_ci": [r8_lo, r8_hi],
        "all_evidence_recall_at_8": all_r8_mean,
        "mrr": mrr_mean,
        "ndcg_at_8": ndcg_mean,
        "answer_f1": f1_mean,
        "answer_f1_ci": [f1_lo, f1_hi],
        "citation_support_rate": cs_mean,
        "answer_citation_gap": gap_val,
        "citation_precision": cp_mean,
        "citation_precision_ci": [cp_lo, cp_hi],
        "citation_recall": cr_mean,
        "citation_locate_rate": cl_mean,
        "refusal_f1": ref_f1,
        "tool_accuracy": round(sum(tool_hits) / len(tool_hits), 4) if tool_hits else 1.0,
        "avg_agent_steps": round(sum(agent_steps_list) / max(1, len(agent_steps_list)), 2),
        "avg_agent_tokens": int(sum(agent_tokens_list) / max(1, len(agent_tokens_list))),
        "avg_latency_ms": int(sum(latencies) / max(1, len(latencies))),
        "p95_latency_ms": p95_lat,
        "item_count": len(detailed_items),
        "by_category": by_category,
        "ragas_enabled": bool(ragas_result.get("enabled")),
        "ragas_faithfulness": ragas_summary.get("faithfulness"),
        "ragas_answer_relevancy": ragas_summary.get("answer_relevancy"),
        "ragas_context_precision": ragas_summary.get("context_precision"),
        "ragas_context_recall": ragas_summary.get("context_recall"),
        "_raw_recalls": recalls,
        "_raw_f1s": f1s,
    }

    report_rel: str | None = None
    if write_report:
        date_tag = datetime.now(UTC).strftime("%Y%m%d")
        rep_dir = REPO_ROOT / "evals" / "reports" / f"{date_tag}-{name}"
        rep_dir.mkdir(parents=True, exist_ok=True)
        public_metrics = {k: v for k, v in metrics.items() if not k.startswith("_")}
        (rep_dir / "metrics.json").write_text(
            json.dumps(public_metrics, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        (rep_dir / "items.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in detailed_items) + "\n",
            encoding="utf-8",
        )
        ragas_rows = ""
        if ragas_result.get("enabled"):
            ragas_rows = (
                f"| RAGAS Faithfulness | {ragas_summary.get('faithfulness')} | — |\n"
                f"| RAGAS Answer Relevancy | {ragas_summary.get('answer_relevancy')} | — |\n"
                f"| RAGAS Context Precision | {ragas_summary.get('context_precision')} | — |\n"
                f"| RAGAS Context Recall | {ragas_summary.get('context_recall')} | — |\n"
            )
        cat_lines = "\n".join(
            f"| `{cat}` | {st['count']} | {st['recall_at_8']:.4f} | {st['all_evidence_recall']:.4f} | {st['mrr']:.4f} |"
            for cat, st in by_category.items()
        )
        md = f"""# Evaluation Report: {name}

- **Dataset**: `{dataset}` ({len(detailed_items)} items)
- **Git Commit**: `{_git_commit()}`
- **Config Hash**: `{cfg_hash}`

| Metric | Value | 95% Bootstrap CI |
|---|---:|---|
| Recall@8 (Fragment) | {r8_mean:.4f} | [{r8_lo:.4f}, {r8_hi:.4f}] |
| All-Evidence Recall@8 | {all_r8_mean:.4f} | — |
| MRR | {mrr_mean:.4f} | — |
| nDCG@8 | {ndcg_mean:.4f} | — |
| Answer F1 (Correctness) | {f1_mean:.4f} | [{f1_lo:.4f}, {f1_hi:.4f}] |
| Citation Support Rate | {cs_mean:.4f} | — |
| Answer-Citation Gap | {gap_val:.4f} | — |
| Citation Precision | {cp_mean:.4f} | [{cp_lo:.4f}, {cp_hi:.4f}] |
| Citation Recall | {cr_mean:.4f} | — |
| Citation Locate Rate | {cl_mean:.4f} | — |
| Refusal F1 | {ref_f1:.4f} | — |
| Tool Accuracy | {metrics["tool_accuracy"]:.4f} | — |
| Avg Agent Steps | {metrics["avg_agent_steps"]:.2f} | — |
| Avg / P95 Latency | {metrics["avg_latency_ms"]} ms / {p95_lat} ms | — |
{ragas_rows}
## Per-Category Breakdown

| Category | Count | Recall@8 | All-Evidence Recall@8 | MRR |
|---|---:|---:|---:|---:|
{cat_lines}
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
