"""Hybrid retrieval pipeline: rewrite+cross-lingual -> batch embed -> parallel dense+sparse -> RRF -> rerank + quota -> batch adjacent expand."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.adapters.embedding.client import _CROSS_LINGUAL_SYNONYMS, EmbeddingClient
from app.adapters.llm.client import LLMClient
from app.adapters.rerank.client import RerankClient
from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.config import Settings
from app.db.models import ChunkORM, PaperORM
from app.domain.chunk import Chunk, RerankSource, RetrievalResult, RetrievedChunk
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

# Lightweight bounded LRU caches to avoid repeated embedding/rerank calls for identical queries
_EMBED_CACHE_MAX = 256
_RERANK_CACHE_MAX = 128
_QUERY_EMBED_CACHE: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
_RERANK_CACHE: OrderedDict[str, tuple[list[float], RerankSource]] = OrderedDict()
_CACHE_LOCK = threading.Lock()


def _cache_get(cache: OrderedDict[Any, Any], key: Any) -> Any:
    with _CACHE_LOCK:
        val = cache.get(key)
        if val is not None:
            cache.move_to_end(key)
        return val


def _cache_put(cache: OrderedDict[Any, Any], key: Any, val: Any, max_size: int) -> None:
    with _CACHE_LOCK:
        cache[key] = val
        cache.move_to_end(key)
        while len(cache) > max_size:
            cache.popitem(last=False)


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

    def _prepare_queries(
        self,
        query: str,
        *,
        history: list[dict[str, str]] | None,
        target_langs: set[str],
        skip_rewrite: bool,
        llm_client: LLMClient | None = None,
    ) -> tuple[str, list[str]]:
        """Merge optional coreference rewrite + cross-lingual expansion into at most 1 LLM call."""
        active_llm = llm_client or self.llm
        standalone = query.strip()
        needs_rewrite = bool(not skip_rewrite and history)
        q_lang = detect_text_lang(standalone)
        needs_en = q_lang in ("zh", "mixed") and ("en" in target_langs or "mixed" in target_langs)
        needs_zh = q_lang == "en" and ("zh" in target_langs or "mixed" in target_langs)
        needs_xling = needs_en or needs_zh

        queries = [standalone]
        if active_llm.is_configured and (needs_rewrite or needs_xling):
            target = "English" if needs_en else "Chinese"
            try:
                if needs_rewrite and needs_xling:
                    hist_text = "\n".join(
                        f"{m['role']}: {m['content'][:160]}" for m in (history or [])[-4:]
                    )
                    out, _ = active_llm.chat_completion(
                        [
                            {
                                "role": "system",
                                "content": (
                                    "Given conversation history and a follow-up academic question, output two lines:\n"
                                    "Line 1: standalone rewritten question in original language.\n"
                                    f"Line 2: concise {target} search translation keeping technical terms accurate."
                                ),
                            },
                            {
                                "role": "user",
                                "content": f"History:\n{hist_text}\n\nQuestion: {standalone}",
                            },
                        ],
                        max_tokens=200,
                        temperature=0.0,
                    )
                    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
                    if lines:
                        standalone = (
                            re.sub(r"^(Line\s*1\s*[:：]|1\.\s*)", "", lines[0]).strip()
                            or standalone
                        )
                        queries = [standalone]
                    if len(lines) >= 2:
                        trans = re.sub(r"^(Line\s*2\s*[:：]|2\.\s*)", "", lines[1]).strip()
                        if trans and trans not in queries:
                            queries.append(trans)
                    return standalone, queries
                if needs_rewrite:
                    hist_text = "\n".join(
                        f"{m['role']}: {m['content'][:160]}" for m in (history or [])[-4:]
                    )
                    rewritten, _ = active_llm.chat_completion(
                        [
                            {
                                "role": "system",
                                "content": "Rewrite the follow-up academic question into a standalone search query using the conversation history. Output only the rewritten question.",
                            },
                            {
                                "role": "user",
                                "content": f"History:\n{hist_text}\n\nQuestion: {standalone}",
                            },
                        ],
                        max_tokens=150,
                        temperature=0.0,
                    )
                    if rewritten.strip():
                        standalone = rewritten.strip()
                        queries = [standalone]
                    return standalone, queries
                if needs_xling:
                    translated, _ = active_llm.chat_completion(
                        [
                            {
                                "role": "system",
                                "content": f"Translate the academic search query into concise {target}, keeping technical terms accurate. Return only the translated query.",
                            },
                            {"role": "user", "content": standalone},
                        ],
                        max_tokens=120,
                        temperature=0.0,
                    )
                    t = translated.strip()
                    if t and t not in queries:
                        queries.append(t)
                    return standalone, queries
            except Exception:
                pass

        # Deterministic offline cross-lingual expansion
        if needs_xling:
            extras: list[str] = []
            for zh_k, en_list in _CROSS_LINGUAL_SYNONYMS.items():
                if needs_en and zh_k in standalone:
                    extras.extend(en_list[:2])
                elif needs_zh and any(w in standalone.lower() for w in en_list):
                    extras.append(zh_k)
            if extras:
                queries.append(" ".join(dict.fromkeys(extras)))
        return standalone, queries

    def _embed_queries_cached(self, queries: list[str]) -> list[list[float]]:
        model_key = f"{self.settings.embedding_provider}:{self.embedding.model}"
        vectors: list[list[float] | None] = []
        missing_idx: list[int] = []
        missing_texts: list[str] = []
        for idx, q in enumerate(queries):
            cached = _cache_get(_QUERY_EMBED_CACHE, (model_key, q))
            if cached is not None:
                vectors.append(cached)
            else:
                vectors.append(None)
                missing_idx.append(idx)
                missing_texts.append(q)

        if missing_texts:
            computed = self.embedding.embed_texts(missing_texts)
            for idx, vec in zip(missing_idx, computed, strict=True):
                vectors[idx] = vec
                _cache_put(_QUERY_EMBED_CACHE, (model_key, queries[idx]), vec, _EMBED_CACHE_MAX)

        return [v for v in vectors if v is not None]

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
        skip_rewrite: bool = False,
        llm_client: LLMClient | None = None,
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

        # 1) Merged query rewrite + cross-lingual expansion (<= 1 LLM call)
        target_langs = {p.lang or "en" for p in papers}
        standalone_query, queries = self._prepare_queries(
            query,
            history=history,
            target_langs=target_langs,
            skip_rewrite=skip_rewrite,
            llm_client=llm_client,
        )
        route = classify_route(standalone_query)
        timings["query_ms"] = int((time.perf_counter() - t0) * 1000)

        # 2) Batch cached embedding
        t_emb = time.perf_counter()
        query_vectors = self._embed_queries_cached(queries)
        timings["embed_ms"] = int((time.perf_counter() - t_emb) * 1000)

        # 3) Parallel hybrid search (dense + sparse) + RRF fusion
        t1 = time.perf_counter()
        dense_scores: dict[str, float] = {}
        sparse_scores: dict[str, float] = {}
        rrf_scores: dict[str, float] = {}
        k_rrf = 60.0
        valid_pids = list(paper_map.keys())
        use_sparse = self.settings.sparse_mode != "none"

        def _search_one(
            q: str, q_vec: list[float]
        ) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
            d_hits = self.vector_store.search_dense(
                user_id=user_id, query_vector=q_vec, paper_ids=valid_pids, limit=30
            )
            s_hits: list[tuple[str, float]] = []
            if use_sparse:
                s_vec = encode_sparse_bm25(q)
                s_hits = self.vector_store.search_sparse(
                    user_id=user_id, sparse_vector=s_vec, paper_ids=valid_pids, limit=30
                )
            return d_hits, s_hits

        if len(queries) > 1:
            with ThreadPoolExecutor(max_workers=min(4, len(queries))) as pool:
                futures = [
                    pool.submit(_search_one, q, q_vec)
                    for q, q_vec in zip(queries, query_vectors, strict=True)
                ]
                search_results = [f.result() for f in futures]
        else:
            search_results = [_search_one(queries[0], query_vectors[0])]

        for d_hits, s_hits in search_results:
            for rank, (cid, sc) in enumerate(d_hits, start=1):
                dense_scores[cid] = max(dense_scores.get(cid, 0.0), sc)
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k_rrf + rank)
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

        # 4) Rerank with lightweight in-process cache (score each language query cleanly & take max)
        t2 = time.perf_counter()
        doc_texts = [c.embed_text for c in ordered_chunks]
        chunk_sig = "|".join(c.id for c in ordered_chunks)

        def _rerank_one(rq: str) -> tuple[list[float], RerankSource]:
            rr_cache_key = hashlib.blake2b(
                f"v2:{self.settings.rerank_provider}:{self.settings.rerank_model}:{rq}:{chunk_sig}".encode(),
                digest_size=16,
            ).hexdigest()
            cached: tuple[list[float], RerankSource] | None = _cache_get(
                _RERANK_CACHE, rr_cache_key
            )
            if cached is not None:
                return cached
            if hasattr(self.rerank, "rerank_with_source"):
                res_pair = self.rerank.rerank_with_source(rq, doc_texts)
            else:
                src: RerankSource = "none" if self.settings.rerank_provider == "none" else "api"
                res_pair = (self.rerank.rerank(rq, doc_texts), src)
            is_transient_fallback = (
                res_pair[1] == "lexical_fallback"
                and self.settings.rerank_provider == "api"
                and bool(self.settings.rerank_api_key.strip())
            )
            if not is_transient_fallback:
                _cache_put(_RERANK_CACHE, rr_cache_key, res_pair, _RERANK_CACHE_MAX)
            return res_pair

        if len(queries) > 1:
            with ThreadPoolExecutor(max_workers=min(4, len(queries))) as pool:
                rr_results = list(pool.map(_rerank_one, queries))
        else:
            rr_results = [_rerank_one(queries[0])]

        rr_scores = [
            max(scores[i] for scores, _ in rr_results) for i in range(len(ordered_chunks))
        ]
        sources = {src for _, src in rr_results}
        rerank_source: RerankSource = (
            "api"
            if "api" in sources
            else ("lexical_fallback" if "lexical_fallback" in sources else "none")
        )
        scored: list[tuple[Chunk, float]] = list(zip(ordered_chunks, rr_scores, strict=True))
        scored.sort(key=lambda x: (x[1], rrf_scores.get(x[0].id, 0.0)), reverse=True)
        timings["rerank_ms"] = int((time.perf_counter() - t2) * 1000)

        # 5) Single-paper vs multi-paper quota selection
        is_multi = len(valid_pids) > 1
        max_n = top_k_multi if is_multi else top_k_single
        selected: list[tuple[Chunk, float]] = []
        selected_ids: set[str] = set()

        if is_multi:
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

        # 6) Batch adjacent expansion for short chunks (<150 tokens) — eliminates N+1 DB queries
        t_exp = time.perf_counter()
        need_next = [(ch.paper_id, ch.seq + 1) for ch, _ in selected if ch.token_count < 150]
        next_map: dict[tuple[str, int], Chunk] = {}
        if need_next:
            conds = [
                and_(ChunkORM.paper_id == pid, ChunkORM.seq == seq) for pid, seq in set(need_next)
            ]
            nxt_rows = db.scalars(select(ChunkORM).where(or_(*conds))).all()
            next_map = {(r.paper_id, r.seq): _orm_to_chunk(r) for r in nxt_rows}

        expanded_selected: list[tuple[Chunk, float]] = []
        for ch, sc in selected:
            if ch.token_count < 150:
                nxt_ch = next_map.get((ch.paper_id, ch.seq + 1))
                if nxt_ch is not None and nxt_ch.section_path == ch.section_path:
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
        timings["expand_ms"] = int((time.perf_counter() - t_exp) * 1000)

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
            rerank_source=rerank_source,
            route=route,
            timings_ms=timings,
        )
