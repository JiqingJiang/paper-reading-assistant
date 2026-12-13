"""Admin & Evaluation Workbench service (FR-30, FR-31, FR-32)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import (
    EvalItemORM,
    EvalRunORM,
    FeedbackORM,
    ModelSettingORM,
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
            with httpx.Client(timeout=10.0) as client:
                r = client.post(
                    f"{base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": "ping"}],
                        "max_tokens": 4,
                    },
                )
                if r.status_code == 200:
                    return {"ok": True, "message": f"模型 {model} 连通性测试通过。"}
                return {"ok": False, "message": f"HTTP {r.status_code}: {r.text[:160]}"}
        except Exception as exc:
            return {"ok": False, "message": f"连接失败：{exc}"}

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

    # === Evaluation Workbench (FR-30) ===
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
        started = datetime.now(UTC)
        res = run_evaluation(dataset=dataset, config=cfg, name=name, write_report=True)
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
                    input={"question": it["question"], "type": it["type"]},
                    output={"refused": it["refused"], "used_tools": it["used_tools"]},
                    scores={"max_score": it["max_score"], "latency_ms": it["latency_ms"]},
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
