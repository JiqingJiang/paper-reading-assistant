"""Qdrant vector store adapter with mandatory tenant (`user_id`) isolation (specs/04 §2)."""

from __future__ import annotations

import uuid
from typing import Any

from qdrant_client import QdrantClient, models

from app.config import Settings

COLLECTION_NAME = "chunks"


def _chunk_point_uuid(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


class QdrantVectorStore:
    """Wraps Qdrant (embedded or server mode) and enforces `user_id` filter on every query."""

    def __init__(self, settings: Settings, *, in_memory: bool = False) -> None:
        self.settings = settings
        if in_memory:
            self.client = QdrantClient(":memory:")
        elif settings.qdrant_mode == "server":
            self.client = QdrantClient(url=settings.qdrant_url)
        else:
            qpath = settings.qdrant_path.resolve()
            qpath.mkdir(parents=True, exist_ok=True)
            self.client = QdrantClient(path=str(qpath))
        self._dense_dim: int | None = None

    def ensure_collection(self, dense_dim: int) -> None:
        if self._dense_dim == dense_dim and self.client.collection_exists(COLLECTION_NAME):
            return
        if not self.client.collection_exists(COLLECTION_NAME):
            self.client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config={
                    "dense": models.VectorParams(
                        size=dense_dim,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    "sparse": models.SparseVectorParams(
                        modifier=models.Modifier.IDF,
                    )
                },
            )
        self._dense_dim = dense_dim

    def upsert_chunks(
        self,
        *,
        user_id: str,
        paper_id: str,
        records: list[dict[str, Any]],
    ) -> None:
        if not user_id or not user_id.strip():
            raise ValueError("user_id is required for vector store upsert")
        if not records:
            return

        dense_dim = len(records[0]["dense"])
        self.ensure_collection(dense_dim)

        points: list[models.PointStruct] = []
        for rec in records:
            sp_indices, sp_values = rec["sparse"]
            points.append(
                models.PointStruct(
                    id=_chunk_point_uuid(rec["chunk_id"]),
                    vector={
                        "dense": rec["dense"],
                        "sparse": models.SparseVector(indices=sp_indices, values=sp_values),
                    },
                    payload={
                        "user_id": user_id,
                        "paper_id": paper_id,
                        "chunk_id": rec["chunk_id"],
                        "kind": rec["kind"],
                        "lang": rec["lang"],
                        "section_path": rec["section_path"],
                        "page_start": rec["page_start"],
                        "page_end": rec["page_end"],
                        "index_version": rec["index_version"],
                    },
                )
            )
        self.client.upsert(collection_name=COLLECTION_NAME, points=points)

    def delete_paper(self, *, user_id: str, paper_id: str) -> None:
        if not user_id or not user_id.strip():
            raise ValueError("user_id is required for vector store delete")
        if not self.client.collection_exists(COLLECTION_NAME):
            return
        self.client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="user_id", match=models.MatchValue(value=user_id)
                        ),
                        models.FieldCondition(
                            key="paper_id", match=models.MatchValue(value=paper_id)
                        ),
                    ]
                )
            ),
        )

    def _build_tenant_filter(
        self, user_id: str, paper_ids: list[str] | None = None
    ) -> models.Filter:
        if not user_id or not user_id.strip():
            raise ValueError("Tenant isolation violation: user_id filter is mandatory")
        must: list[models.Condition] = [
            models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id))
        ]
        if paper_ids is not None:
            must.append(models.FieldCondition(key="paper_id", match=models.MatchAny(any=paper_ids)))
        return models.Filter(must=must)

    def search_dense(
        self,
        *,
        user_id: str,
        query_vector: list[float],
        paper_ids: list[str] | None = None,
        limit: int = 30,
    ) -> list[tuple[str, float]]:
        q_filter = self._build_tenant_filter(user_id, paper_ids)
        if not self.client.collection_exists(COLLECTION_NAME):
            return []
        res = self.client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            using="dense",
            query_filter=q_filter,
            limit=limit,
        )
        return [
            (str((pt.payload or {}).get("chunk_id", "")), float(pt.score))
            for pt in res.points
            if pt.payload and pt.payload.get("chunk_id")
        ]

    def search_sparse(
        self,
        *,
        user_id: str,
        sparse_vector: tuple[list[int], list[float]],
        paper_ids: list[str] | None = None,
        limit: int = 30,
    ) -> list[tuple[str, float]]:
        q_filter = self._build_tenant_filter(user_id, paper_ids)
        if not self.client.collection_exists(COLLECTION_NAME):
            return []
        indices, values = sparse_vector
        res = self.client.query_points(
            collection_name=COLLECTION_NAME,
            query=models.SparseVector(indices=indices, values=values),
            using="sparse",
            query_filter=q_filter,
            limit=limit,
        )
        return [
            (str((pt.payload or {}).get("chunk_id", "")), float(pt.score))
            for pt in res.points
            if pt.payload and pt.payload.get("chunk_id")
        ]
