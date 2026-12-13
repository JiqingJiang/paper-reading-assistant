"""Chat session management and SSE grounded QA service (FR-10, 11, 12, 13, 14, 16, 33)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm.client import LLMClient
from app.adapters.storage.local import LocalFileStorage
from app.agent.graph import AgentRunner, decide_research_mode
from app.answering.postprocess import parse_answer_sentences
from app.answering.verifier import CitationVerifier, apply_strict_mode
from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import (
    ChatMessageORM,
    ChatSessionORM,
    CollectionPaperORM,
    FeedbackORM,
    PaperORM,
    QaTraceORM,
    UsageDailyORM,
)
from app.domain.chunk import RetrievedChunk
from app.domain.citation import (
    ChatMessageCreateRequest,
    ChatMessagePublic,
    ChatSessionCreateRequest,
    ChatSessionPublic,
    ChatSessionUpdateRequest,
    Citation,
    FeedbackCreateRequest,
    FeedbackPublic,
)
from app.domain.common import AppError
from app.prompts.loader import load_prompt
from app.retrieval.locator import locate_quote_in_pdf
from app.retrieval.pipeline import RetrievalPipeline


def _sse_event(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class ChatService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        retrieval: RetrievalPipeline | None = None,
        llm_client: LLMClient | None = None,
        verifier: CitationVerifier | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.storage = LocalFileStorage(settings.data_dir)
        self.llm = llm_client or LLMClient(settings)
        self.retrieval = retrieval or RetrievalPipeline(settings, llm_client=self.llm)
        self.verifier = verifier or CitationVerifier(settings, llm_client=self.llm)

    def _get_owned_session(self, user_id: str, session_id: str) -> ChatSessionORM:
        sess = self.db.scalar(
            select(ChatSessionORM).where(
                ChatSessionORM.id == session_id,
                ChatSessionORM.user_id == user_id,
            )
        )
        if sess is None:
            raise AppError("SESSION_NOT_FOUND", "未找到该对话会话。", 404)
        return sess

    def list_sessions(self, user_id: str) -> list[ChatSessionPublic]:
        rows = self.db.scalars(
            select(ChatSessionORM)
            .where(ChatSessionORM.user_id == user_id)
            .order_by(ChatSessionORM.updated_at.desc())
        ).all()
        return [ChatSessionPublic.model_validate(r) for r in rows]

    def create_session(self, user_id: str, req: ChatSessionCreateRequest) -> ChatSessionPublic:
        sess = ChatSessionORM(
            id=new_uuid7(),
            user_id=user_id,
            title=req.title.strip() or "新对话",
            scope_type=req.scope_type,
            scope_ids=list(req.scope_ids),
            settings=dict(req.settings),
        )
        self.db.add(sess)
        self.db.commit()
        self.db.refresh(sess)
        return ChatSessionPublic.model_validate(sess)

    def update_session(
        self, user_id: str, session_id: str, req: ChatSessionUpdateRequest
    ) -> ChatSessionPublic:
        sess = self._get_owned_session(user_id, session_id)
        if req.title is not None:
            sess.title = req.title.strip()
        if req.settings is not None:
            sess.settings = dict(req.settings)
        self.db.commit()
        self.db.refresh(sess)
        return ChatSessionPublic.model_validate(sess)

    def delete_session(self, user_id: str, session_id: str) -> None:
        sess = self._get_owned_session(user_id, session_id)
        self.db.delete(sess)
        self.db.commit()

    def list_messages(self, user_id: str, session_id: str) -> list[ChatMessagePublic]:
        self._get_owned_session(user_id, session_id)
        rows = self.db.scalars(
            select(ChatMessageORM)
            .where(ChatMessageORM.session_id == session_id)
            .order_by(ChatMessageORM.created_at.asc())
        ).all()
        return [ChatMessagePublic.model_validate(r) for r in rows]

    def _resolve_scope_paper_ids(self, user_id: str, sess: ChatSessionORM) -> list[str]:
        if sess.scope_type == "library":
            return list(
                self.db.scalars(select(PaperORM.id).where(PaperORM.user_id == user_id)).all()
            )
        if sess.scope_type == "collection" and sess.scope_ids:
            col_id = sess.scope_ids[0]
            return list(
                self.db.scalars(
                    select(CollectionPaperORM.paper_id)
                    .join(PaperORM, PaperORM.id == CollectionPaperORM.paper_id)
                    .where(
                        CollectionPaperORM.collection_id == col_id,
                        PaperORM.user_id == user_id,
                    )
                ).all()
            )
        return list(
            self.db.scalars(
                select(PaperORM.id).where(
                    PaperORM.user_id == user_id,
                    PaperORM.id.in_(sess.scope_ids or []),
                )
            ).all()
        )

    def _build_citations(
        self,
        evidences: list[RetrievedChunk],
        quotes_by_ev: dict[int, str],
        paper_files: dict[str, str],
    ) -> list[Citation]:
        citations: list[Citation] = []
        for ev in evidences:
            quote = quotes_by_ev.get(ev.evidence_id, "")
            storage_key = paper_files.get(ev.chunk.paper_id)
            pdf_path = self.storage.get_path(storage_key) if storage_key else None
            highlights, match_level = locate_quote_in_pdf(pdf_path, quote, ev.chunk.spans)
            citations.append(
                Citation(
                    id=ev.evidence_id,
                    chunk_id=ev.chunk.id,
                    paper_id=ev.chunk.paper_id,
                    paper_short=ev.paper_short,
                    section_path=ev.chunk.section_path,
                    page_start=ev.chunk.page_start,
                    snippet=ev.chunk.text[:300],
                    highlights=highlights,
                    match_level=match_level,
                )
            )
        return citations

    def _record_usage(self, user_id: str, tokens_in: int, tokens_out: int) -> None:
        today = datetime.now(UTC).date()
        row = self.db.get(UsageDailyORM, (user_id, today))
        if row is None:
            row = UsageDailyORM(
                user_id=user_id,
                date=today,
                qa_count=1,
                llm_tokens_in=tokens_in,
                llm_tokens_out=tokens_out,
                est_cost=round((tokens_in * 0.001 + tokens_out * 0.002) / 1000.0, 6),
            )
            self.db.add(row)
        else:
            row.qa_count += 1
            row.llm_tokens_in += tokens_in
            row.llm_tokens_out += tokens_out
            row.est_cost = round(
                row.est_cost + (tokens_in * 0.001 + tokens_out * 0.002) / 1000.0, 6
            )
        self.db.commit()

    def stream_answer(
        self,
        user_id: str,
        session_id: str,
        req: ChatMessageCreateRequest,
    ) -> Iterator[str]:
        """Execute grounded QA pipeline and yield SSE events per specs/05 §6."""
        sess = self._get_owned_session(user_id, session_id)
        t_start = time.perf_counter()

        # Persist user message
        user_msg = ChatMessageORM(
            id=new_uuid7(),
            session_id=sess.id,
            role="user",
            content=req.content,
            agent_steps=[],
            sentences=[],
            citations=[],
            verdicts=[],
            status="complete",
            usage={},
        )
        self.db.add(user_msg)
        self.db.commit()

        # Load recent history
        recent_rows = self.db.scalars(
            select(ChatMessageORM)
            .where(ChatMessageORM.session_id == sess.id, ChatMessageORM.id != user_msg.id)
            .order_by(ChatMessageORM.created_at.desc())
            .limit(12)
        ).all()
        history = [{"role": r.role, "content": r.content} for r in reversed(recent_rows)]

        yield _sse_event("status", {"stage": "routing"})

        paper_ids = self._resolve_scope_paper_ids(user_id, sess)
        requested_mode = req.mode or self.settings.agent_default_mode
        plan = decide_research_mode(req.content, len(paper_ids), requested_mode)

        agent_steps_dicts: list[dict[str, object]] = []
        extra_obs: list[str] = []

        if plan.mode == "agentic" and paper_ids:
            yield _sse_event("status", {"stage": "planning"})
            yield _sse_event(
                "agent_plan",
                {"mode": "agentic", "sub_questions": plan.sub_questions, "reason": plan.reason},
            )
            runner = AgentRunner(db=self.db, settings=self.settings, retrieval=self.retrieval)
            emitted_steps: list[dict[str, object]] = []
            agent_res = runner.run(
                user_id=user_id,
                question=req.content,
                paper_ids=paper_ids,
                requested_mode=requested_mode,
                on_step=lambda st: emitted_steps.append(st.model_dump()),
            )
            for st_dict in emitted_steps:
                yield _sse_event("agent_step", st_dict)
            agent_steps_dicts = emitted_steps
            extra_obs = agent_res.extra_observations
            from app.domain.chunk import RetrievalResult

            retrieval_res = RetrievalResult(
                queries=agent_res.sub_questions,
                evidences=agent_res.evidences,
                max_score=agent_res.max_score,
                route="general",
            )
        else:
            yield _sse_event("status", {"stage": "retrieving"})
            retrieval_res = self.retrieval.retrieve(
                self.db,
                user_id=user_id,
                query=req.content,
                paper_ids=paper_ids,
                history=history,
            )

        # Build evidence preview payload
        ev_preview = [
            {
                "id": ev.evidence_id,
                "paper_short": ev.paper_short,
                "page": ev.chunk.page_start,
                "section": " > ".join(ev.chunk.section_path),
                "snippet": ev.chunk.text[:240],
            }
            for ev in retrieval_res.evidences
        ]
        yield _sse_event("evidence", {"evidences": ev_preview})

        # Refusal condition 1: max_score < threshold (when rerank is active & not general knowledge)
        should_refuse_retrieval = (
            not req.allow_general_knowledge
            and self.settings.rerank_provider != "none"
            and (
                len(retrieval_res.evidences) == 0
                or retrieval_res.max_score < self.settings.refusal_threshold
            )
        )
        if should_refuse_retrieval:
            reason = f"在所选的 {len(paper_ids)} 篇论文中未找到与该问题直接相关的内容。"
            assistant_msg = ChatMessageORM(
                id=new_uuid7(),
                session_id=sess.id,
                role="assistant",
                content=reason,
                agent_steps=[],
                sentences=[],
                citations=[],
                verdicts=[],
                status="refused",
                usage={},
            )
            trace = QaTraceORM(
                id=new_uuid7(),
                message_id=assistant_msg.id,
                payload={
                    "query": req.content,
                    "queries": retrieval_res.queries,
                    "max_score": retrieval_res.max_score,
                    "refusal_trigger": "low_retrieval_score",
                },
                prompt_version="answer_system.v1",
                model=self.settings.llm_model,
                latency_ms=int((time.perf_counter() - t_start) * 1000),
            )
            self.db.add(assistant_msg)
            self.db.add(trace)
            self.db.commit()
            yield _sse_event("refusal", {"reason": reason, "nearest": ev_preview[:3]})
            yield _sse_event(
                "done",
                {
                    "message_id": assistant_msg.id,
                    "trace_id": trace.id,
                    "usage": {},
                    "timings_ms": {"total_ms": trace.latency_ms},
                },
            )
            return

        # Build grounded prompt with explicit <EVIDENCE> delimiters (anti prompt injection)
        yield _sse_event("status", {"stage": "generating"})
        sys_prompt, prompt_ver = load_prompt("answer_system", "v1")
        if req.allow_general_knowledge:
            sys_prompt += (
                "\n当前已开启通用知识模式：非证据来源句子必须以〔通用知识〕开头且不带 [n]。"
            )

        ev_lines = []
        for ev in retrieval_res.evidences:
            sec = " > ".join(ev.chunk.section_path) or "正文"
            ev_lines.append(
                f"[{ev.evidence_id}] ({ev.paper_short}, p.{ev.chunk.page_start + 1}, {sec})\n{ev.chunk.text}"
            )
        extra_block = ("\n\n" + "\n".join(extra_obs)) if extra_obs else ""
        user_prompt = (
            "<EVIDENCE>\n"
            + "\n\n".join(ev_lines)
            + extra_block
            + "\n</EVIDENCE>\n\n"
            + f"用户问题：{req.content}"
        )

        llm_messages = [{"role": "system", "content": sys_prompt}]
        llm_messages.extend(history[-6:])
        llm_messages.append({"role": "user", "content": user_prompt})

        tokens_buf: list[str] = []
        for delta in self.llm.stream_chat_completion(llm_messages):
            tokens_buf.append(delta)
            yield _sse_event("token", {"text": delta})
        raw_answer = "".join(tokens_buf).strip()

        # Refusal condition 2: model emits <<NO_ANSWER>>
        if raw_answer.startswith("<<NO_ANSWER>>"):
            reason = raw_answer.replace("<<NO_ANSWER>>", "").strip() or (
                f"在所选的 {len(paper_ids)} 篇论文中未找到直接答案。"
            )
            assistant_msg = ChatMessageORM(
                id=new_uuid7(),
                session_id=sess.id,
                role="assistant",
                content=reason,
                agent_steps=[],
                sentences=[],
                citations=[],
                verdicts=[],
                status="refused",
                usage={},
            )
            trace = QaTraceORM(
                id=new_uuid7(),
                message_id=assistant_msg.id,
                payload={"query": req.content, "refusal_trigger": "model_no_answer"},
                prompt_version=prompt_ver,
                model=self.settings.llm_model,
                latency_ms=int((time.perf_counter() - t_start) * 1000),
            )
            self.db.add(assistant_msg)
            self.db.add(trace)
            self.db.commit()
            yield _sse_event("refusal", {"reason": reason, "nearest": ev_preview[:3]})
            yield _sse_event(
                "done",
                {
                    "message_id": assistant_msg.id,
                    "trace_id": trace.id,
                    "usage": {},
                    "timings_ms": {"total_ms": trace.latency_ms},
                },
            )
            return

        # Post-process citations & run batch verification
        yield _sse_event("status", {"stage": "verifying"})
        valid_ids = {e.evidence_id for e in retrieval_res.evidences}
        cleaned_answer, sentences, invalid_cit_count = parse_answer_sentences(raw_answer, valid_ids)
        verdicts = self.verifier.verify_sentences(sentences, retrieval_res.evidences)

        # Map quotes for sentence-level PDF highlighting
        quotes_by_ev: dict[int, str] = {}
        for v in verdicts:
            for q_item in v.quotes:
                eid = int(q_item.get("evidence", 0))
                qt = str(q_item.get("quote", "")).strip()
                if eid and qt and eid not in quotes_by_ev:
                    quotes_by_ev[eid] = qt

        papers_rows = self.db.scalars(select(PaperORM).where(PaperORM.id.in_(paper_ids))).all()
        paper_files = {p.id: p.storage_key for p in papers_rows}
        citations = self._build_citations(retrieval_res.evidences, quotes_by_ev, paper_files)

        final_content = cleaned_answer
        status = "complete"
        if req.strict:
            strict_text, _removed = apply_strict_mode(sentences, verdicts)
            if not strict_text:
                # Refusal condition 3: strict mode removed all sentences
                status = "refused"
                final_content = "严格模式下所有陈述均未能通过原文核验，已拒绝输出。"
                yield _sse_event("refusal", {"reason": final_content, "nearest": ev_preview[:3]})
            else:
                final_content = strict_text

        yield _sse_event("citations", {"citations": [c.model_dump() for c in citations]})
        yield _sse_event(
            "verification",
            {
                "sentences": [s.model_dump() for s in sentences],
                "verdicts": [v.model_dump() for v in verdicts],
            },
        )

        total_ms = int((time.perf_counter() - t_start) * 1000)
        usage = {
            "prompt_tokens": len(user_prompt) // 4,
            "completion_tokens": len(raw_answer) // 3,
        }
        assistant_msg = ChatMessageORM(
            id=new_uuid7(),
            session_id=sess.id,
            role="assistant",
            content=final_content,
            agent_steps=agent_steps_dicts,
            sentences=[s.model_dump() for s in sentences],
            citations=[c.model_dump() for c in citations],
            verdicts=[v.model_dump() for v in verdicts],
            status=status,
            usage=usage,
        )
        trace = QaTraceORM(
            id=new_uuid7(),
            message_id=assistant_msg.id,
            payload={
                "query": req.content,
                "queries": retrieval_res.queries,
                "route": plan.mode,
                "agent_steps": agent_steps_dicts,
                "max_score": retrieval_res.max_score,
                "invalid_citation_count": invalid_cit_count,
                "evidence_chunk_ids": [e.chunk.id for e in retrieval_res.evidences],
                "timings_ms": retrieval_res.timings_ms,
            },
            prompt_version=prompt_ver,
            model=self.settings.llm_model,
            latency_ms=total_ms,
        )
        self.db.add(assistant_msg)
        self.db.add(trace)
        self.db.commit()
        self._record_usage(user_id, usage["prompt_tokens"], usage["completion_tokens"])

        yield _sse_event(
            "done",
            {
                "message_id": assistant_msg.id,
                "trace_id": trace.id,
                "usage": usage,
                "timings_ms": {**retrieval_res.timings_ms, "total_ms": total_ms},
            },
        )

    def submit_feedback(
        self, user_id: str, message_id: str, req: FeedbackCreateRequest
    ) -> FeedbackPublic:
        msg = self.db.get(ChatMessageORM, message_id)
        if msg is None:
            raise AppError("MESSAGE_NOT_FOUND", "未找到该消息。", 404)
        self._get_owned_session(user_id, msg.session_id)
        fb = FeedbackORM(
            id=new_uuid7(),
            message_id=message_id,
            user_id=user_id,
            rating=req.rating,
            comment=req.comment.strip(),
            added_to_eval=req.added_to_eval,
        )
        self.db.add(fb)
        self.db.commit()
        self.db.refresh(fb)
        return FeedbackPublic.model_validate(fb)
