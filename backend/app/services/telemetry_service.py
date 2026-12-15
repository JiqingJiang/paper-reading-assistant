"""Zero-friction implicit telemetry & data flywheel service."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.base import Base, new_uuid7
from app.db.models import (
    ChatMessageORM,
    ChatSessionORM,
    FeedbackORM,
    PaperORM,
    QaTraceORM,
    TelemetryEventORM,
)
from app.domain.telemetry import (
    FlywheelCandidate,
    FlywheelHarvestResponse,
    FlywheelOverviewResponse,
    TelemetryEventIn,
)
from app.evals.runner import REPO_ROOT

# Strict allow-list for structured metadata: prevents accidental capture of raw paper text or PII
_ALLOWED_META_KEYS = frozenset(
    {
        "verdict_label",
        "match_level",
        "locate_status",
        "error_category",
        "route",
        "termination_reason",
        "latency_ms",
        "confidence",
        "page",
        "source",
    }
)


def _sanitize_meta(raw: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for k, v in (raw or {}).items():
        if k not in _ALLOWED_META_KEYS:
            continue
        if isinstance(v, (bool, int, float)) or v is None:
            clean[k] = v
        elif isinstance(v, str):
            clean[k] = v[:64]
    return clean


class TelemetryService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        bind = self.db.get_bind()
        if bind is not None:
            Base.metadata.create_all(bind=bind, tables=[cast(Table, TelemetryEventORM.__table__)])

    def record_events(self, user_id: str, events: list[TelemetryEventIn]) -> int:
        if not events:
            return 0
        count = 0
        for ev in events[:50]:
            self.db.add(
                TelemetryEventORM(
                    id=new_uuid7(),
                    user_id=user_id,
                    event_type=ev.event_type,
                    paper_id=ev.paper_id,
                    session_id=ev.session_id,
                    message_id=ev.message_id,
                    citation_id=ev.citation_id,
                    meta=_sanitize_meta(ev.meta),
                )
            )
            count += 1
        self.db.commit()
        return count

    def get_flywheel_overview(self, *, days: int = 30) -> FlywheelOverviewResponse:
        window = max(1, min(days, 365))
        cutoff = datetime.now(UTC) - timedelta(days=window)

        events = list(
            self.db.scalars(
                select(TelemetryEventORM)
                .where(TelemetryEventORM.created_at >= cutoff)
                .order_by(TelemetryEventORM.created_at.desc())
                .limit(5000)
            ).all()
        )
        event_counts: dict[str, int] = {}
        clicked_msg_ids: set[str] = set()
        positive_msg_ids: set[str] = set()
        for ev in events:
            event_counts[ev.event_type] = event_counts.get(ev.event_type, 0) + 1
            if ev.event_type == "citation_click" and ev.message_id:
                clicked_msg_ids.add(ev.message_id)
            if ev.event_type in ("answer_copy", "answer_save_note") and ev.message_id:
                positive_msg_ids.add(ev.message_id)

        trace_rows = self.db.execute(
            select(QaTraceORM, ChatMessageORM, ChatSessionORM)
            .join(ChatMessageORM, QaTraceORM.message_id == ChatMessageORM.id)
            .join(ChatSessionORM, ChatMessageORM.session_id == ChatSessionORM.id)
            .where(QaTraceORM.created_at >= cutoff)
            .order_by(QaTraceORM.created_at.desc())
            .limit(500)
        ).all()

        fb_rows = list(self.db.scalars(select(FeedbackORM)).all())
        fb_by_msg: dict[str, FeedbackORM] = {f.message_id: f for f in fb_rows}

        total_qa = len(trace_rows)
        located_cits = 0
        total_cits = 0
        budget_hits = 0
        error_fb_msgs = 0
        candidates: list[FlywheelCandidate] = []

        for trace, msg, sess in trace_rows:
            payload = dict(trace.payload or {})
            fb = fb_by_msg.get(msg.id)
            if fb and fb.rating in ("down", "citation_error"):
                error_fb_msgs += 1

            cits = list(msg.citations or [])
            has_unlocated = False
            has_unsupported = False
            for c in cits:
                if not isinstance(c, dict):
                    continue
                total_cits += 1
                loc_st = str(c.get("locate_status") or "")
                m_lvl = str(c.get("match_level") or "")
                if loc_st == "located" or m_lvl in ("exact", "fuzzy"):
                    located_cits += 1
                elif loc_st == "unlocated" or m_lvl == "none":
                    has_unlocated = True
                if c.get("verdict_label") == "unsupported":
                    has_unsupported = True

            term_reason = str(payload.get("termination_reason") or "")
            if term_reason in ("max_steps", "token_budget", "timeout"):
                budget_hits += 1

            reasons: list[str] = []
            priority: str = "low"
            if fb and fb.rating == "citation_error":
                reasons.append("用户标记引用错误")
                priority = "high"
            elif fb and fb.rating == "down":
                reasons.append("用户点踩反馈")
                priority = "high"
            if has_unsupported:
                reasons.append("包含未支持引用")
                if priority != "high":
                    priority = "medium"
            if has_unlocated:
                reasons.append("存在无法定位的引用")
                if priority == "low":
                    priority = "medium"
            if msg.status == "refused":
                reasons.append("检索/核验触发拒答")
            if term_reason in ("max_steps", "token_budget", "timeout"):
                reasons.append(f"Agent 触发预算上限 ({term_reason})")

            if reasons:
                candidates.append(
                    FlywheelCandidate(
                        message_id=msg.id,
                        session_id=sess.id,
                        priority=priority,  # type: ignore[arg-type]
                        reasons=reasons,
                        query_preview=str(payload.get("query") or "")[:120],
                        verdicts_summary=dict(payload.get("verdicts_summary") or {}),
                        feedback_rating=fb.rating if fb else None,
                        already_in_eval=bool(fb.added_to_eval) if fb else False,
                        created_at=trace.created_at.isoformat(),
                    )
                )

        priority_order = {"high": 0, "medium": 1, "low": 2}
        candidates.sort(key=lambda c: (c.already_in_eval, priority_order[c.priority]))

        sample_loaded = event_counts.get("onboarding_sample_loaded", 0)
        first_jump = event_counts.get("onboarding_first_citation_jump", 0)

        return FlywheelOverviewResponse(
            window_days=window,
            total_qa_messages=total_qa,
            total_telemetry_events=len(events),
            event_counts=event_counts,
            implicit_positive_rate=round(len(positive_msg_ids) / total_qa, 4) if total_qa else 0.0,
            citation_click_rate=round(len(clicked_msg_ids) / total_qa, 4) if total_qa else 0.0,
            citation_locate_rate=round(located_cits / total_cits, 4) if total_cits else 1.0,
            citation_error_rate=round(error_fb_msgs / total_qa, 4) if total_qa else 0.0,
            onboarding_completion_rate=(
                round(min(1.0, first_jump / sample_loaded), 4) if sample_loaded else 0.0
            ),
            budget_hit_rate=round(budget_hits / total_qa, 4) if total_qa else 0.0,
            pending_badcase_count=sum(1 for c in candidates if not c.already_in_eval),
            badcase_candidates=candidates[:50],
        )

    def harvest_badcases(
        self, *, admin_user_id: str, message_ids: list[str] | None = None, limit: int = 20
    ) -> FlywheelHarvestResponse:
        overview = self.get_flywheel_overview(days=90)
        target_ids = set(message_ids or [])
        selected = [
            c
            for c in overview.badcase_candidates
            if not c.already_in_eval and (not target_ids or c.message_id in target_ids)
        ][:limit]

        if not selected:
            return FlywheelHarvestResponse(harvested_count=0, item_ids=[])

        ds_dir = REPO_ROOT / "evals" / "datasets" / "badcases"
        ds_dir.mkdir(parents=True, exist_ok=True)
        items_file = ds_dir / "items.jsonl"
        existing_cnt = (
            sum(1 for ln in items_file.read_text(encoding="utf-8").splitlines() if ln.strip())
            if items_file.exists()
            else 0
        )

        harvested_ids: list[str] = []
        with items_file.open("a", encoding="utf-8") as fh:
            for cand in selected:
                msg = self.db.get(ChatMessageORM, cand.message_id)
                if msg is None:
                    continue
                sess = self.db.get(ChatSessionORM, msg.session_id)
                pdf_name = ""
                if sess and sess.scope_ids:
                    paper = self.db.get(PaperORM, sess.scope_ids[0])
                    if paper:
                        pdf_name = paper.filename
                existing_cnt += 1
                item_id = f"bc{existing_cnt:03d}"
                record = {
                    "id": item_id,
                    "pdf": pdf_name,
                    "type": "citation_error" if "用户标记引用错误" in cand.reasons else "factual",
                    "question": cand.query_preview,
                    "gold_answer": (msg.content or "")[:300],
                    "gold_evidences": [],
                    "answerable": msg.status != "refused",
                    "flywheel_reasons": cand.reasons,
                    "source_message_id": msg.id,
                }
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                harvested_ids.append(item_id)

                fb = self.db.scalar(select(FeedbackORM).where(FeedbackORM.message_id == msg.id))
                if fb is None:
                    self.db.add(
                        FeedbackORM(
                            id=new_uuid7(),
                            message_id=msg.id,
                            user_id=admin_user_id,
                            rating="down",
                            comment=f"flywheel auto-harvest: {', '.join(cand.reasons)}",
                            added_to_eval=True,
                        )
                    )
                else:
                    fb.added_to_eval = True

        self.db.commit()
        return FlywheelHarvestResponse(
            harvested_count=len(harvested_ids),
            item_ids=harvested_ids,
        )
