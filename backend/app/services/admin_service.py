"""Admin, Observability & Evaluation Workbench service (FR-30, FR-31, FR-32)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.security import decrypt_secret, redact_secrets, validate_outbound_url
from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import (
    ChatMessageORM,
    ChatSessionORM,
    EvalItemORM,
    EvalRunORM,
    FeedbackORM,
    LLMProviderORM,
    ModelSettingORM,
    PaperORM,
    QaTraceORM,
    UsageDailyORM,
    UserORM,
)
from app.domain.auth import UserPublic
from app.domain.common import AppError
from app.evals.runner import REPO_ROOT, load_eval_config, run_evaluation


class AdminEvalService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    # === Admin Users & Usage (FR-32) ===
    def list_users(self) -> list[UserPublic]:
        rows = self.db.scalars(select(UserORM).order_by(UserORM.created_at.asc())).all()
        return [UserPublic.model_validate(r) for r in rows]

    def update_user(
        self, target_user_id: str, *, is_active: bool | None, daily_quota_override: int | None
    ) -> UserPublic:
        user = self.db.get(UserORM, target_user_id)
        if user is None:
            raise AppError("USER_NOT_FOUND", "未找到该用户。", 404)
        if is_active is not None:
            user.is_active = is_active
        if daily_quota_override is not None:
            user.daily_quota_override = daily_quota_override
        self.db.commit()
        self.db.refresh(user)
        return UserPublic.model_validate(user)

    def get_usage(self) -> list[dict[str, Any]]:
        rows = self.db.scalars(
            select(UsageDailyORM).order_by(UsageDailyORM.date.desc()).limit(200)
        ).all()
        return [
            {
                "user_id": r.user_id,
                "date": r.date.isoformat(),
                "parse_pages": r.parse_pages,
                "qa_count": r.qa_count,
                "llm_tokens_in": r.llm_tokens_in,
                "llm_tokens_out": r.llm_tokens_out,
                "est_cost": r.est_cost,
            }
            for r in rows
        ]

    # === Model Settings (FR-31) ===
    def get_model_settings(self) -> dict[str, Any]:
        stored = {r.key: r.value for r in self.db.scalars(select(ModelSettingORM)).all()}
        return {
            "llm_base_url": stored.get("llm", {}).get("base_url", self.settings.llm_base_url),
            "llm_model": stored.get("llm", {}).get("model", self.settings.llm_model),
            "llm_api_key_configured": bool(
                stored.get("llm", {}).get("api_key") or self.settings.llm_api_key
            ),
            "embedding_provider": stored.get("embedding", {}).get(
                "provider", self.settings.embedding_provider
            ),
            "embedding_model": stored.get("embedding", {}).get(
                "model", self.settings.embedding_model
            ),
            "rerank_provider": stored.get("rerank", {}).get(
                "provider", self.settings.rerank_provider
            ),
            "rerank_model": stored.get("rerank", {}).get("model", self.settings.rerank_model),
        }

    def save_model_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        for section in ("llm", "embedding", "rerank"):
            if section in payload and isinstance(payload[section], dict):
                self.db.merge(ModelSettingORM(key=section, value=payload[section]))
        self.db.commit()
        return self.get_model_settings()

    def test_model_connection(self, *, base_url: str, api_key: str, model: str) -> dict[str, Any]:
        if not api_key:
            return {"ok": False, "message": "未填写 API Key（系统当前可运行在离线演示模式）。"}
        try:
            safe_url = validate_outbound_url(
                base_url, allow_private=self.settings.allow_private_outbound
            )
        except AppError as exc:
            return {"ok": False, "message": exc.message}
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.post(
                    f"{safe_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": "ping"}],
                        "max_tokens": 4,
                    },
                )
                if r.status_code == 200:
                    return {"ok": True, "message": f"模型 {model} 连通性测试通过。"}
                return {
                    "ok": False,
                    "message": f"HTTP {r.status_code}: {redact_secrets(r.text[:160])}",
                }
        except Exception as exc:
            return {"ok": False, "message": f"连接失败：{redact_secrets(str(exc)[:160])}"}

    # === Observability & Trace Monitoring ===
    def get_trace_metadata(self, message_id: str) -> dict[str, Any]:
        trace = self.db.scalar(select(QaTraceORM).where(QaTraceORM.message_id == message_id))
        if trace is None:
            raise AppError("TRACE_NOT_FOUND", "未找到该问答 Trace。", 404)
        authorized = (
            self.db.scalar(
                select(FeedbackORM).where(
                    FeedbackORM.message_id == message_id,
                    FeedbackORM.added_to_eval.is_(True),
                )
            )
            is not None
        )
        payload = dict(trace.payload or {})
        if not authorized:
            # Privacy rule (specs/07 §4): hide raw question text unless user consented via feedback
            payload.pop("query", None)
            payload.pop("queries", None)
        return {
            "id": trace.id,
            "message_id": trace.message_id,
            "prompt_version": trace.prompt_version,
            "model": trace.model,
            "latency_ms": trace.latency_ms,
            "user_consented": authorized,
            "payload": payload,
        }

    def list_traces(
        self,
        *,
        limit: int = 50,
        route: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        rows = self.db.execute(
            select(QaTraceORM, ChatMessageORM, ChatSessionORM)
            .join(ChatMessageORM, QaTraceORM.message_id == ChatMessageORM.id)
            .join(ChatSessionORM, ChatMessageORM.session_id == ChatSessionORM.id)
            .order_by(QaTraceORM.created_at.desc())
            .limit(max(1, min(limit, 200)))
        ).all()

        fb_rows = self.db.scalars(select(FeedbackORM)).all()
        fb_by_msg: dict[str, FeedbackORM] = {f.message_id: f for f in fb_rows}

        items: list[dict[str, Any]] = []
        latencies: list[int] = []
        ttfts: list[int] = []
        refused_cnt = 0
        verdict_sup = 0
        verdict_total = 0
        total_prompt_tokens = 0
        total_completion_tokens = 0
        model_counts: dict[str, int] = {}

        for trace, msg, sess in rows:
            p = dict(trace.payload or {})
            tr_route = str(p.get("route") or ("agentic" if msg.agent_steps else "fast_rag"))
            if route and tr_route != route:
                continue
            if status and msg.status != status:
                continue

            timings = dict(p.get("timings_ms") or {})
            usage = dict(p.get("usage") or msg.usage or {})
            v_sum = dict(p.get("verdicts_summary") or {})
            if not v_sum and msg.verdicts:
                v_sum = {
                    "supported": sum(1 for v in msg.verdicts if v.get("label") == "supported"),
                    "partial": sum(1 for v in msg.verdicts if v.get("label") == "partial"),
                    "unsupported": sum(1 for v in msg.verdicts if v.get("label") == "unsupported"),
                    "total": len(msg.verdicts),
                }

            latencies.append(trace.latency_ms)
            if timings.get("ttft_ms"):
                ttfts.append(int(timings["ttft_ms"]))
            if msg.status == "refused":
                refused_cnt += 1
            verdict_sup += int(v_sum.get("supported", 0)) + int(v_sum.get("partial", 0))
            verdict_total += int(v_sum.get("total", 0))
            total_prompt_tokens += int(usage.get("prompt_tokens", 0) or 0)
            total_completion_tokens += int(usage.get("completion_tokens", 0) or 0)
            m_name = trace.model or str(usage.get("model") or "unknown")
            model_counts[m_name] = model_counts.get(m_name, 0) + 1

            fb = fb_by_msg.get(msg.id)
            items.append(
                {
                    "trace_id": trace.id,
                    "message_id": msg.id,
                    "session_id": sess.id,
                    "session_title": sess.title,
                    "created_at": trace.created_at.isoformat(),
                    "query": str(p.get("query") or ""),
                    "standalone_query": str(p.get("standalone_query") or ""),
                    "answer_preview": (msg.content or "")[:200],
                    "route": tr_route,
                    "status": msg.status,
                    "model": m_name,
                    "provider": str(p.get("provider") or usage.get("provider") or ""),
                    "thinking_depth": str(p.get("thinking_depth") or "off"),
                    "methodology": p.get("methodology"),
                    "agent_step_count": len(p.get("agent_steps") or msg.agent_steps or []),
                    "evidence_count": len(
                        p.get("evidences_detail") or p.get("evidence_chunk_ids") or []
                    ),
                    "max_score": p.get("max_score"),
                    "latency_ms": trace.latency_ms,
                    "ttft_ms": timings.get("ttft_ms"),
                    "timings_ms": timings,
                    "usage": usage,
                    "verdicts_summary": v_sum,
                    "feedback_rating": fb.rating if fb else None,
                    "added_to_eval": bool(fb.added_to_eval) if fb else False,
                }
            )

        sorted_lat = sorted(latencies)
        p95_lat = sorted_lat[int(len(sorted_lat) * 0.95)] if sorted_lat else 0
        summary = {
            "total_traces": len(items),
            "avg_latency_ms": int(sum(latencies) / len(latencies)) if latencies else 0,
            "p95_latency_ms": p95_lat,
            "avg_ttft_ms": int(sum(ttfts) / len(ttfts)) if ttfts else 0,
            "refusal_rate": round(refused_cnt / len(items), 4) if items else 0.0,
            "citation_support_rate": (
                round(verdict_sup / verdict_total, 4) if verdict_total else 1.0
            ),
            "total_prompt_tokens": total_prompt_tokens,
            "total_completion_tokens": total_completion_tokens,
            "model_distribution": model_counts,
        }
        return {"summary": summary, "items": items}

    def get_trace_detail(self, message_id: str) -> dict[str, Any]:
        row = self.db.execute(
            select(QaTraceORM, ChatMessageORM, ChatSessionORM)
            .join(ChatMessageORM, QaTraceORM.message_id == ChatMessageORM.id)
            .join(ChatSessionORM, ChatMessageORM.session_id == ChatSessionORM.id)
            .where(QaTraceORM.message_id == message_id)
        ).first()
        if row is None:
            raise AppError("TRACE_NOT_FOUND", "未找到该问答 Trace。", 404)
        trace, msg, sess = row
        p = dict(trace.payload or {})
        return {
            "trace_id": trace.id,
            "message_id": msg.id,
            "session_id": sess.id,
            "session_title": sess.title,
            "created_at": trace.created_at.isoformat(),
            "model": trace.model,
            "prompt_version": trace.prompt_version,
            "status": msg.status,
            "latency_ms": trace.latency_ms,
            "query": str(p.get("query") or ""),
            "standalone_query": str(p.get("standalone_query") or ""),
            "queries": list(p.get("queries") or []),
            "route": str(p.get("route") or "fast_rag"),
            "plan_reason": str(p.get("plan_reason") or ""),
            "methodology": p.get("methodology"),
            "provider": str(p.get("provider") or ""),
            "thinking_depth": str(p.get("thinking_depth") or "off"),
            "thinking_text": str(p.get("thinking_text") or ""),
            "agent_steps": list(p.get("agent_steps") or msg.agent_steps or []),
            "evidences_detail": list(p.get("evidences_detail") or []),
            "verdicts": list(msg.verdicts or []),
            "verdicts_summary": dict(p.get("verdicts_summary") or {}),
            "system_prompt_preview": str(p.get("system_prompt_preview") or ""),
            "user_prompt_preview": str(p.get("user_prompt_preview") or ""),
            "answer": msg.content,
            "usage": dict(p.get("usage") or msg.usage or {}),
            "timings_ms": dict(p.get("timings_ms") or {}),
            "max_score": p.get("max_score"),
        }

    def promote_trace_to_eval(
        self,
        *,
        user_id: str,
        message_id: str,
        gold_answer: str = "",
        q_type: str = "factual",
    ) -> dict[str, Any]:
        detail = self.get_trace_detail(message_id)
        msg = self.db.get(ChatMessageORM, message_id)
        sess = self.db.get(ChatSessionORM, msg.session_id) if msg else None
        pdf_name = ""
        if sess and sess.scope_ids:
            paper = self.db.get(PaperORM, sess.scope_ids[0])
            if paper:
                pdf_name = paper.filename

        ds_dir = REPO_ROOT / "evals" / "datasets" / "badcases"
        ds_dir.mkdir(parents=True, exist_ok=True)
        items_file = ds_dir / "items.jsonl"
        existing_cnt = (
            sum(1 for ln in items_file.read_text(encoding="utf-8").splitlines() if ln.strip())
            if items_file.exists()
            else 0
        )
        new_item = {
            "id": f"bc{existing_cnt + 1:03d}",
            "pdf": pdf_name,
            "type": q_type,
            "question": detail["query"] or detail["standalone_query"],
            "gold_answer": gold_answer.strip() or detail["answer"][:300],
            "gold_evidences": [],
            "answerable": detail["status"] != "refused",
            "source_message_id": message_id,
        }
        with items_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(new_item, ensure_ascii=False) + "\n")

        fb = self.db.scalar(select(FeedbackORM).where(FeedbackORM.message_id == message_id))
        if fb is None:
            self.db.add(
                FeedbackORM(
                    id=new_uuid7(),
                    message_id=message_id,
                    user_id=user_id,
                    rating="down",
                    comment="promoted from trace monitor",
                    added_to_eval=True,
                )
            )
        else:
            fb.added_to_eval = True
        self.db.commit()
        return {"dataset": "badcases", "item": new_item}

    # === Evaluation Workbench (FR-30) ===
    def _resolve_eval_llm_overrides(self) -> dict[str, str]:
        provider = self.db.scalar(
            select(LLMProviderORM).where(LLMProviderORM.is_default.is_(True))
        ) or self.db.scalar(select(LLMProviderORM).order_by(LLMProviderORM.created_at.asc()))
        if provider and provider.api_key:
            plain_key = decrypt_secret(provider.api_key, self.settings.effective_encryption_key)
            if plain_key:
                return {
                    "llm_base_url": provider.base_url,
                    "llm_api_key": plain_key,
                    "llm_model": provider.default_model or self.settings.llm_model,
                }
        return {}

    def list_datasets(self) -> list[dict[str, Any]]:
        ds_root = REPO_ROOT / "evals" / "datasets"
        out: list[dict[str, Any]] = []
        if ds_root.exists():
            for d in sorted(ds_root.iterdir()):
                items_file = d / "items.jsonl"
                if d.is_dir() and items_file.exists():
                    cnt = sum(
                        1
                        for ln in items_file.read_text(encoding="utf-8").splitlines()
                        if ln.strip()
                    )
                    out.append({"name": d.name, "item_count": cnt})
        return out

    def list_runs(self) -> list[dict[str, Any]]:
        rows = self.db.scalars(select(EvalRunORM).order_by(EvalRunORM.created_at.desc())).all()
        return [
            {
                "id": r.id,
                "name": r.name,
                "dataset": r.dataset,
                "config": r.config,
                "config_hash": r.config_hash,
                "git_commit": r.git_commit,
                "status": r.status,
                "metrics": r.metrics,
                "report_path": r.report_path,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def trigger_run(
        self, *, dataset: str, name: str, config_overrides: dict[str, Any]
    ) -> dict[str, Any]:
        base_cfg = load_eval_config(REPO_ROOT / "evals" / "configs" / "default.yaml")
        cfg = {**base_cfg, **config_overrides}
        llm_overrides = (
            self._resolve_eval_llm_overrides()
            if (cfg.get("use_llm") or cfg.get("use_ragas"))
            else {}
        )
        started = datetime.now(UTC)
        res = run_evaluation(
            dataset=dataset,
            config=cfg,
            name=name,
            write_report=True,
            llm_overrides=llm_overrides,
        )
        finished = datetime.now(UTC)

        run_orm = EvalRunORM(
            id=new_uuid7(),
            name=name,
            dataset=dataset,
            config=cfg,
            config_hash=res["config_hash"],
            git_commit=res["git_commit"],
            status="done",
            metrics=res["metrics"],
            report_path=res["report_path"],
            started_at=started,
            finished_at=finished,
        )
        self.db.add(run_orm)
        self.db.flush()
        for it in res["items"]:
            self.db.add(
                EvalItemORM(
                    id=new_uuid7(),
                    run_id=run_orm.id,
                    item_id=str(it["item_id"]),
                    input={
                        "question": it["question"],
                        "type": it["type"],
                        "standalone_query": it.get("standalone_query"),
                        "gold_answer": it.get("gold_answer", ""),
                    },
                    output={
                        "refused": it["refused"],
                        "used_tools": it["used_tools"],
                        "pred_answer": it.get("pred_answer", ""),
                        "retrieved_preview": it.get("retrieved_preview", []),
                    },
                    scores={
                        "max_score": it["max_score"],
                        "recall_at_8": it.get("recall_at_8"),
                        "all_evidence_recall": it.get("all_evidence_recall"),
                        "mrr": it.get("mrr"),
                        "answer_f1": it.get("answer_f1"),
                        "citation_precision": it.get("citation_precision"),
                        "ragas": it.get("ragas"),
                        "latency_ms": it["latency_ms"],
                    },
                    judge_reason="",
                )
            )
        self.db.commit()
        return {
            "id": run_orm.id,
            "name": run_orm.name,
            "dataset": run_orm.dataset,
            "metrics": run_orm.metrics,
            "report_path": run_orm.report_path,
        }

    def list_run_items(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.db.scalars(select(EvalItemORM).where(EvalItemORM.run_id == run_id)).all()
        return [
            {
                "id": r.id,
                "item_id": r.item_id,
                "input": r.input,
                "output": r.output,
                "scores": r.scores,
                "judge_reason": r.judge_reason,
            }
            for r in rows
        ]
