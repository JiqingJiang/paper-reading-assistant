"""Hybrid retrieval pipeline: rewrite -> cross-lingual -> dense+sparse -> RRF -> rerank + quota -> adjacent expand."""

from __future__ import annotations

import re
import time
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.embedding.client import _CROSS_LINGUAL_SYNONYMS, EmbeddingClient
from app.adapters.llm.client import LLMClient
from app.adapters.rerank.client import RerankClient
from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.config import Settings
from app.db.models import ChunkORM, PaperORM
from app.domain.chunk import Chunk, RetrievalResult, RetrievedChunk
from app.domain.document import Span
from app.indexing.indexer import get_vector_store
from app.indexing.sparse import encode_sparse_bm25
from app.indexing.tokenizer import count_tokens
from app.parsing.postprocess import detect_text_lang

_METADATA_QUERY_RE = re.compile(
    r"(作者|年份|哪一年|期刊|会议|发表在|who wrote|which venue|year)", re.I
)
_TABLE_NUMERIC_RE = re.compile(
    r"(多少|最高|最低|对比|差值|提升|百分比|F1|Recall|MRR|BLEU|table|表\s*\d)", re.I
)


def make_paper_short_name(paper: PaperORM) -> str:
    if paper.short_name:
        return paper.short_name
    authors = paper.authors or []
    year_str = str(paper.year) if paper.year else ""
    if authors:
        first = str(authors[0]).strip()
        if re.search(r"[\u4e00-\u9fff]", first):
            return f"{first}{year_str}"
        surname = first.split()[-1] if first.split() else first
        return f"{surname}{year_str}"
    title = (paper.title or paper.filename or "Paper").strip()
    words = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]{1,4}", title)
    return "".join(words[:3])[:20] + year_str


def _orm_to_chunk(row: ChunkORM) -> Chunk:
    return Chunk(
        id=row.id,
        paper_id=row.paper_id,
        seq=row.seq,
        kind=row.kind,  # type: ignore[arg-type]
        block_ids=list(row.block_ids or []),
        spans=[Span.model_validate(s) for s in (row.spans or [])],
        section_path=list(row.section_path or []),
        text=row.text,
        embed_text=row.embed_text,
        token_count=row.token_count,
        lang=(row.lang or "en"),  # type: ignore[arg-type]
        page_start=row.page_start,
        page_end=row.page_end,
        index_version=row.index_version,
    )


def classify_route(query: str) -> Literal["metadata", "table_numeric", "general"]:
    if _TABLE_NUMERIC_RE.search(query):
        return "table_numeric"
    if _METADATA_QUERY_RE.search(query):
        return "metadata"
    return "general"


class RetrievalPipeline:
    def __init__(
        self,
        settings: Settings,
        *,
        vector_store: QdrantVectorStore | None = None,
        embedding_client: EmbeddingClient | None = None,
        rerank_client: RerankClient | None = None,
        llm_client: LLMClient | None = None,
    ) -> None:
        self.settings = settings
        self.vector_store = vector_store or get_vector_store(settings)
        self.embedding = embedding_client or EmbeddingClient(settings)
        self.rerank = rerank_client or RerankClient(settings)
        self.llm = llm_client or LLMClient(settings)

    def _expand_cross_lingual(self, query: str, target_langs: set[str]) -> list[str]:
        queries = [query]
        q_lang = detect_text_lang(query)
        needs_en = q_lang in ("zh", "mixed") and ("en" in target_langs or "mixed" in target_langs)
        needs_zh = q_lang == "en" and ("zh" in target_langs or "mixed" in target_langs)
        if not (needs_en or needs_zh):
            return queries

        if self.llm.is_configured:
            target = "English" if needs_en else "Chinese"
            try:
                translated, _ = self.llm.chat_completion(
                    [
                        {
                            "role": "system",
                            "content": f"Translate the academic search query into concise {target}, keeping technical terms accurate. Return only the translated query.",
                        },
                        {"role": "user", "content": query},
                    ],
                    max_tokens=120,
                    temperature=0.0,
                )
                t = translated.strip()
                if t and t not in queries:
                    queries.append(t)
                    return queries
            except Exception:
                pass

        # Deterministic offline cross-lingual expansion
        extras: list[str] = []
        for zh_k, en_list in _CROSS_LINGUAL_SYNONYMS.items():
            if needs_en and zh_k in query:
                extras.extend(en_list[:2])
            elif needs_zh and any(w in query.lower() for w in en_list):
                extras.append(zh_k)
        if extras:
            queries.append(" ".join(dict.fromkeys(extras)))
        return queries

    def retrieve(
        self,
        db: Session,
        *,
        user_id: str,
        query: str,
        paper_ids: list[str],
        history: list[dict[str, str]] | None = None,
        top_k_single: int = 8,
        top_k_multi: int = 12,
        context_budget_tokens: int = 6000,
    ) -> RetrievalResult:
        t0 = time.perf_counter()
        timings: dict[str, int] = {}

        if not paper_ids:
            return RetrievalResult(queries=[query], evidences=[], max_score=0.0, route="general")

        papers = db.scalars(
            select(PaperORM).where(PaperORM.user_id == user_id, PaperORM.id.in_(paper_ids))
        ).all()
        paper_map = {p.id: p for p in papers}
        if not paper_map:
            return RetrievalResult(queries=[query], evidences=[], max_score=0.0, route="general")

        # 1) Query rewrite (only when conversation history exists)
        standalone_query = query.strip()
        if history and self.llm.is_configured:
            try:
                hist_text = "\n".join(f"{m['role']}: {m['content'][:160]}" for m in history[-4:])
                rewritten, _ = self.llm.chat_completion(
                    [
                        {
                            "role": "system",
                            "content": "Rewrite the follow-up academic question into a standalone search query using the conversation history. Output only the rewritten question.",
                        },
                        {
                            "role": "user",
                            "content": f"History:\n{hist_text}\n\nQuestion: {standalone_query}",
                        },
                    ],
                    max_tokens=150,
                    temperature=0.0,
                )
                if rewritten.strip():
                    standalone_query = rewritten.strip()
            except Exception:
                pass

        # 2) Cross-lingual expansion
        target_langs = {p.lang or "en" for p in papers}
        queries = self._expand_cross_lingual(standalone_query, target_langs)
        route = classify_route(standalone_query)
        timings["query_ms"] = int((time.perf_counter() - t0) * 1000)

        # 3) Hybrid search (dense + sparse) + RRF fusion
        t1 = time.perf_counter()
        dense_scores: dict[str, float] = {}
        sparse_scores: dict[str, float] = {}
        rrf_scores: dict[str, float] = {}
        k_rrf = 60.0

        valid_pids = list(paper_map.keys())
        for q in queries:
            q_vec = self.embedding.embed_query(q)
            d_hits = self.vector_store.search_dense(
                user_id=user_id, query_vector=q_vec, paper_ids=valid_pids, limit=30
            )
            for rank, (cid, sc) in enumerate(d_hits, start=1):
                dense_scores[cid] = max(dense_scores.get(cid, 0.0), sc)
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k_rrf + rank)

            if self.settings.sparse_mode != "none":
                s_vec = encode_sparse_bm25(q)
                s_hits = self.vector_store.search_sparse(
                    user_id=user_id, sparse_vector=s_vec, paper_ids=valid_pids, limit=30
                )
                for rank, (cid, sc) in enumerate(s_hits, start=1):
                    sparse_scores[cid] = max(sparse_scores.get(cid, 0.0), sc)
                    rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k_rrf + rank)

        top_candidate_ids = [
            cid for cid, _ in sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:40]
        ]
        timings["search_ms"] = int((time.perf_counter() - t1) * 1000)

        if not top_candidate_ids:
            return RetrievalResult(
                queries=queries, evidences=[], max_score=0.0, route=route, timings_ms=timings
            )

        rows = db.scalars(select(ChunkORM).where(ChunkORM.id.in_(top_candidate_ids))).all()
        chunk_map = {r.id: _orm_to_chunk(r) for r in rows}
        ordered_chunks = [chunk_map[cid] for cid in top_candidate_ids if cid in chunk_map]

        # 4) Rerank
        t2 = time.perf_counter()
        rerank_query = " ".join(queries)
        rr_scores = self.rerank.rerank(rerank_query, [c.embed_text for c in ordered_chunks])
        scored: list[tuple[Chunk, float]] = list(zip(ordered_chunks, rr_scores, strict=True))
        scored.sort(key=lambda x: (x[1], rrf_scores.get(x[0].id, 0.0)), reverse=True)
        timings["rerank_ms"] = int((time.perf_counter() - t2) * 1000)

        # 5) Single-paper vs multi-paper quota selection
        is_multi = len(valid_pids) > 1
        max_n = top_k_multi if is_multi else top_k_single
        selected: list[tuple[Chunk, float]] = []
        selected_ids: set[str] = set()

        if is_multi:
            # Guarantee at least 1 top chunk per paper (when score >= 0.15)
            by_paper: dict[str, list[tuple[Chunk, float]]] = {}
            for item in scored:
                by_paper.setdefault(item[0].paper_id, []).append(item)
            for pid in valid_pids:
                cands = by_paper.get(pid, [])
                if cands and cands[0][1] >= 0.15:
                    selected.append(cands[0])
                    selected_ids.add(cands[0][0].id)
            for item in scored:
                if len(selected) >= max_n:
                    break
                if item[0].id not in selected_ids:
                    selected.append(item)
                    selected_ids.add(item[0].id)
        else:
            selected = scored[:max_n]

        max_score = max((s for _, s in selected), default=0.0)

        # 6) Adjacent expansion for short chunks (<150 tokens) within same section
        expanded_selected: list[tuple[Chunk, float]] = []
        for ch, sc in selected:
            if ch.token_count < 150:
                nxt = db.scalar(
                    select(ChunkORM).where(
                        ChunkORM.paper_id == ch.paper_id,
                        ChunkORM.seq == ch.seq + 1,
                    )
                )
                if nxt is not None and (nxt.section_path or []) == ch.section_path:
                    nxt_ch = _orm_to_chunk(nxt)
                    ch = ch.model_copy(
                        update={
                            "text": ch.text + "\n\n" + nxt_ch.text,
                            "spans": [*ch.spans, *nxt_ch.spans],
                            "block_ids": [*ch.block_ids, *nxt_ch.block_ids],
                            "page_end": max(ch.page_end, nxt_ch.page_end),
                            "token_count": ch.token_count + nxt_ch.token_count,
                        }
                    )
            expanded_selected.append((ch, sc))

        # 7) Enforce context token budget & order by (paper, seq)
        kept: list[tuple[Chunk, float]] = []
        total_tok = 0
        for ch, sc in sorted(expanded_selected, key=lambda x: x[1], reverse=True):
            t_c = ch.token_count or count_tokens(ch.text)
            if kept and total_tok + t_c > context_budget_tokens:
                continue
            kept.append((ch, sc))
            total_tok += t_c

        kept.sort(key=lambda x: (x[0].paper_id, x[0].seq))
        evidences: list[RetrievedChunk] = []
        for idx, (ch, sc) in enumerate(kept, start=1):
            p_orm = paper_map[ch.paper_id]
            evidences.append(
                RetrievedChunk(
                    evidence_id=idx,
                    chunk=ch,
                    paper_short=make_paper_short_name(p_orm),
                    paper_title=p_orm.title or p_orm.filename,
                    dense_score=dense_scores.get(ch.id, 0.0),
                    sparse_score=sparse_scores.get(ch.id, 0.0),
                    rrf_score=rrf_scores.get(ch.id, 0.0),
                    rerank_score=sc,
                )
            )

        return RetrievalResult(
            queries=queries,
            evidences=evidences,
            max_score=round(max_score, 4),
            route=route,
            timings_ms=timings,
        )
