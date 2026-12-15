"""Indexing pipeline: ParsedDocument -> Chunks (SQL) -> Dense+Sparse Vectors (Qdrant)."""

from __future__ import annotations

import contextlib
import hashlib
import struct
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.adapters.embedding.client import EmbeddingClient
from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.config import Settings
from app.db.models import ChunkORM, EmbeddingCacheORM
from app.domain.chunk import Chunk
from app.domain.document import ParsedDocument
from app.indexing.chunker import chunk_document
from app.indexing.sparse import encode_sparse_bm25

_shared_qdrant_store: QdrantVectorStore | None = None
_shared_qdrant_key: tuple[str, str] | None = None


def get_vector_store(settings: Settings) -> QdrantVectorStore:
    """Return a shared QdrantVectorStore instance (required for embedded file lock safety)."""
    global _shared_qdrant_store, _shared_qdrant_key
    key = (settings.qdrant_mode, str(settings.qdrant_path.resolve()))
    if _shared_qdrant_store is None or _shared_qdrant_key != key:
        _shared_qdrant_store = QdrantVectorStore(settings)
        _shared_qdrant_key = key
    return _shared_qdrant_store


def reset_vector_store() -> None:
    global _shared_qdrant_store, _shared_qdrant_key
    if _shared_qdrant_store is not None:
        with contextlib.suppress(Exception):
            _shared_qdrant_store.client.close()
    _shared_qdrant_store = None
    _shared_qdrant_key = None


def _pack_vector(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack_vector(raw: bytes) -> list[float]:
    n = len(raw) // 4
    return list(struct.unpack(f"<{n}f", raw))


class IndexingPipeline:
    def __init__(
        self,
        settings: Settings,
        *,
        vector_store: QdrantVectorStore | None = None,
        embedding_client: EmbeddingClient | None = None,
    ) -> None:
        self.settings = settings
        self.vector_store = vector_store or get_vector_store(settings)
        self.embedding = embedding_client or EmbeddingClient(settings)

    def _embed_with_cache(self, db: Session, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self.embedding.model
        keys = [hashlib.sha256(f"{model}:{t}".encode()).hexdigest() for t in texts]
        vectors: list[list[float] | None] = [None] * len(texts)
        missing_by_key: dict[str, tuple[str, list[int]]] = {}

        for idx, k in enumerate(keys):
            cached = db.get(EmbeddingCacheORM, (k, model))
            if cached is not None:
                vectors[idx] = _unpack_vector(cached.vector)
            elif k in missing_by_key:
                missing_by_key[k][1].append(idx)
            else:
                missing_by_key[k] = (texts[idx], [idx])

        if missing_by_key:
            unique_keys = list(missing_by_key.keys())
            unique_texts = [missing_by_key[k][0] for k in unique_keys]
            computed = self.embedding.embed_texts(unique_texts)
            for k, vec in zip(unique_keys, computed, strict=True):
                for idx in missing_by_key[k][1]:
                    vectors[idx] = vec
                db.merge(
                    EmbeddingCacheORM(
                        key=k,
                        model=model,
                        vector=_pack_vector(vec),
                    )
                )
            db.commit()

        return [v for v in vectors if v is not None]

    def index_document(
        self,
        db: Session,
        *,
        user_id: str,
        doc: ParsedDocument,
        include_context_header: bool = True,
    ) -> list[Chunk]:
        chunks = chunk_document(
            doc,
            strategy=self.settings.chunk_strategy,
            embedding_model=self.settings.embedding_model,
            include_context_header=include_context_header,
        )

        # Idempotent replace in SQL & Qdrant
        db.execute(delete(ChunkORM).where(ChunkORM.paper_id == doc.paper_id))
        self.vector_store.delete_paper(user_id=user_id, paper_id=doc.paper_id)

        if not chunks:
            db.commit()
            return []

        for ch in chunks:
            db.add(
                ChunkORM(
                    id=ch.id,
                    paper_id=ch.paper_id,
                    seq=ch.seq,
                    kind=ch.kind,
                    section_path=ch.section_path,
                    text=ch.text,
                    embed_text=ch.embed_text,
                    token_count=ch.token_count,
                    lang=ch.lang,
                    page_start=ch.page_start,
                    page_end=ch.page_end,
                    spans=[s.model_dump() for s in ch.spans],
                    block_ids=ch.block_ids,
                    index_version=ch.index_version,
                )
            )
        db.commit()

        dense_vecs = self._embed_with_cache(db, [c.embed_text for c in chunks])
        records: list[dict[str, Any]] = []
        for ch, dvec in zip(chunks, dense_vecs, strict=True):
            svec = (
                encode_sparse_bm25(ch.embed_text)
                if self.settings.sparse_mode != "none"
                else ([0], [0.0])
            )
            records.append(
                {
                    "chunk_id": ch.id,
                    "dense": dvec,
                    "sparse": svec,
                    "kind": ch.kind,
                    "lang": ch.lang,
                    "section_path": ch.section_path,
                    "page_start": ch.page_start,
                    "page_end": ch.page_end,
                    "index_version": ch.index_version,
                }
            )
        self.vector_store.upsert_chunks(user_id=user_id, paper_id=doc.paper_id, records=records)
        return chunks
