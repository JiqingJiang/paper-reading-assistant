"""Regression tests for Issue #1 (cross-lingual false refusal) and Issue #2 (citation density & tool tags)."""

from __future__ import annotations

from app.adapters.rerank.client import RerankClient
from app.answering.postprocess import parse_answer_sentences
from app.answering.verifier import CitationVerifier, aggregate_citation_verdicts
from app.config import Settings
from app.domain.chunk import Chunk, RetrievalResult, RetrievedChunk
from app.domain.citation import ChatMessageCreateRequest
from app.retrieval.pipeline import RetrievalPipeline
from app.services.chat_service import ChatService


class _StubTranslationLLM:
    is_configured = True

    def __init__(self, translated: str) -> None:
        self.translated = translated
        self.calls: int = 0

    def chat_completion(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        self.calls += 1
        return self.translated, {}


def _make_evidence(eid: int, text: str) -> RetrievedChunk:
    return RetrievedChunk(
        evidence_id=eid,
        chunk=Chunk(
            id=f"p1:c{eid}",
            paper_id="p1",
            seq=eid,
            text=text,
            embed_text=text,
            lang="en",
            page_start=0,
            page_end=0,
        ),
        paper_short="Vaswani2017",
        paper_title="Attention Is All You Need",
    )


def test_rerank_client_reports_source() -> None:
    settings_fallback = Settings(rerank_provider="api", rerank_api_key="")
    scores, src = RerankClient(settings_fallback).rerank_with_source(
        "self-attention", ["Self-attention connects all positions in O(1)."]
    )
    assert src == "lexical_fallback"
    assert len(scores) == 1

    settings_none = Settings(rerank_provider="none")
    scores_none, src_none = RerankClient(settings_none).rerank_with_source("q", ["doc"])
    assert src_none == "none"
    assert scores_none == [1.0]


def test_prepare_queries_uses_override_active_llm() -> None:
    # Default settings has empty LLM key (self.llm.is_configured == False)
    settings = Settings(llm_api_key="")
    pipeline = RetrievalPipeline(settings, vector_store=object())  # type: ignore[arg-type]
    stub_llm = _StubTranslationLLM("What problem does Transformer solve?")

    standalone, queries = pipeline._prepare_queries(
        "这篇论文解决了什么核心痛点？",
        history=None,
        target_langs={"en"},
        skip_rewrite=True,
        llm_client=stub_llm,  # type: ignore[arg-type]
    )
    assert standalone == "这篇论文解决了什么核心痛点？"
    assert stub_llm.calls == 1
    assert "What problem does Transformer solve?" in queries


def test_postprocess_strips_pseudo_tool_tags_and_tracks_blocks() -> None:
    raw = (
        "- Transformer removes recurrence and relies on self-attention. "
        "It achieves 28.4 BLEU on WMT 2014 EN-DE [1][表格工具结果].\n"
        "- The model uses 8 P100 GPUs [安全计算结果]."
    )
    cleaned, sents, invalid_cnt = parse_answer_sentences(raw, {1})
    assert "[表格工具结果]" not in cleaned
    assert "[安全计算结果]" not in cleaned
    assert invalid_cnt == 0
    assert len(sents) == 3
    # First two sentences share block 0; third sentence is block 1
    assert sents[0].block_idx == 0
    assert sents[1].block_idx == 0
    assert sents[2].block_idx == 1


def test_verifier_inherits_block_citations_without_skipping_verification() -> None:
    ev = _make_evidence(
        1,
        "The Transformer relies entirely on self-attention to compute representations and achieves 28.4 BLEU on WMT 2014 EN-DE.",
    )
    # Block 0 has two sentences: first has no explicit [1], second has [1].
    # Block 1 has an unrelated fabricated sentence with no citation at all.
    answer = (
        "- Transformer relies on self-attention to compute representations. "
        "It achieves 28.4 BLEU on WMT 2014 EN-DE [1].\n"
        "- Completely uncited quantum teleportation claim achieving 99.9% accuracy."
    )
    _, sents, _ = parse_answer_sentences(answer, {1})
    verifier = CitationVerifier(Settings(llm_api_key="", llm_judge_api_key=""))
    verdicts = verifier.verify_sentences(sents, [ev])
    by_idx = {v.sentence_idx: v for v in verdicts}

    # First sentence inherits [1] and passes lexical entailment verification
    assert by_idx[0].label == "supported"
    assert by_idx[1].label == "supported"
    # Standalone uncited block is still flagged uncited
    assert by_idx[2].label == "uncited"


def test_verifier_catches_fabricated_sentence_even_with_block_inheritance() -> None:
    ev = _make_evidence(1, "The Transformer achieves 28.4 BLEU on WMT 2014 EN-DE.")
    # First sentence is fabricated (zero overlap with evidence), second sentence cites [1]
    answer = (
        "- Quantum entanglement accelerates photosynthesis by 500x. "
        "The Transformer achieves 28.4 BLEU on WMT 2014 EN-DE [1]."
    )
    _, sents, _ = parse_answer_sentences(answer, {1})
    verifier = CitationVerifier(Settings(llm_api_key="", llm_judge_api_key=""))
    verdicts = verifier.verify_sentences(sents, [ev])
    by_idx = {v.sentence_idx: v for v in verdicts}

    # Inherited citation still undergoes entailment verification and catches fabrication
    assert by_idx[0].label == "unsupported"
    assert by_idx[1].label == "supported"

    # Aggregation must NOT drop inherited unsupported verdicts on badge [1]
    agg = aggregate_citation_verdicts(sents, verdicts)
    assert agg[1]["verdict_label"] == "unsupported"


def test_postprocess_parses_grouped_citations_and_cleans_invalid_ids() -> None:
    raw = (
        "Transformer achieves 28.4 BLEU [1, 2]. "
        "It trains in 3.5 days [1，99] and uses 8 GPUs [2、1]."
    )
    cleaned, sents, invalid_cnt = parse_answer_sentences(raw, {1, 2})
    assert invalid_cnt == 1
    assert "99" not in cleaned
    assert len(sents) == 2
    assert sents[0].citation_ids == [1, 2]
    assert sents[1].citation_ids == [1, 2]


def test_chat_service_online_vs_offline_refusal_gate_matrix(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.db.base import Base
    from app.db.models import ChatSessionORM, PaperORM, UserORM

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db_session = Session(engine)

    user = UserORM(id="u-gate", email="gate@example.com", password_hash="x", display_name="G")
    paper = PaperORM(
        id="p-gate",
        user_id=user.id,
        file_sha256="0" * 64,
        filename="attention.pdf",
        storage_key="papers/p-gate/original.pdf",
        size_bytes=1024,
        title="Attention Is All You Need",
        lang="en",
        status="ready",
    )
    sess = ChatSessionORM(
        id="s-gate",
        user_id=user.id,
        title="Test",
        scope_type="paper",
        scope_ids=[paper.id],
        settings={},
    )
    db_session.add_all([user, paper, sess])
    db_session.commit()

    ev = _make_evidence(1, "The Transformer achieves 28.4 BLEU on WMT 2014 EN-DE.")

    class _StubRetrieval:
        def __init__(self, score: float, src: str) -> None:
            self.score = score
            self.src = src

        def retrieve(self, *args, **kwargs) -> RetrievalResult:  # type: ignore[no-untyped-def]
            return RetrievalResult(
                queries=["这篇论文的效果如何？", "How does this paper perform?"],
                evidences=[ev],
                max_score=self.score,
                rerank_source=self.src,  # type: ignore[arg-type]
            )

    class _StubLLM:
        def __init__(self, configured: bool) -> None:
            self.is_configured = configured

        def stream_chat_completion(self, messages, **kwargs):  # type: ignore[no-untyped-def]
            yield "该论文在 WMT 2014 英德任务上达到 28.4 BLEU [1]。"

    def _run_case(*, configured: bool, score: float, src: str) -> list[str]:
        settings = Settings(data_dir=tmp_path, rerank_provider="api", refusal_threshold=0.35)
        svc = ChatService(
            db_session,
            settings,
            retrieval=_StubRetrieval(score, src),  # type: ignore[arg-type]
            llm_client=_StubLLM(configured),  # type: ignore[arg-type]
        )
        req = ChatMessageCreateRequest(content="这篇论文的效果如何？", mode="fast")
        return list(svc.stream_answer(user.id, sess.id, req))

    # 1) Online + API + gray-zone score (0.20 < 0.35): should NOT refuse at retrieval gate
    ev1 = _run_case(configured=True, score=0.20, src="api")
    assert any(e.startswith("event: token") for e in ev1)
    assert not any(e.startswith("event: refusal") for e in ev1)

    # 2) Online + API + extreme irrelevant score (0.02 < 0.05): should refuse
    ev2 = _run_case(configured=True, score=0.02, src="api")
    assert any(e.startswith("event: refusal") for e in ev2)

    # 3) Online + lexical_fallback + low score (0.02): delegate to LLM instead of hard-refusing
    ev3 = _run_case(configured=True, score=0.02, src="lexical_fallback")
    assert any(e.startswith("event: token") for e in ev3)
    assert not any(e.startswith("event: refusal") for e in ev3)

    # 4) Offline (CI/smoke20) + 0.20 < 0.35: keep strict refusal gate
    ev4 = _run_case(configured=False, score=0.20, src="lexical_fallback")
    assert any(e.startswith("event: refusal") for e in ev4)
