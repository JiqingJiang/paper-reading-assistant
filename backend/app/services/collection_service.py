"""Collection (课题) management service (FR-02)."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import new_uuid7
from app.db.models import CollectionORM, CollectionPaperORM, PaperORM
from app.domain.collection import (
    CollectionAddPapersRequest,
    CollectionAddPapersResponse,
    CollectionCreateRequest,
    CollectionPublic,
    CollectionUpdateRequest,
)
from app.domain.common import AppError


class CollectionService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def _get_owned_collection(self, user_id: str, collection_id: str) -> CollectionORM:
        col = self.db.scalar(
            select(CollectionORM).where(
                CollectionORM.id == collection_id,
                CollectionORM.user_id == user_id,
            )
        )
        if col is None:
            raise AppError("COLLECTION_NOT_FOUND", "未找到该课题。", 404)
        return col

    def _to_public(self, col: CollectionORM) -> CollectionPublic:
        count = (
            self.db.scalar(
                select(func.count())
                .select_from(CollectionPaperORM)
                .where(CollectionPaperORM.collection_id == col.id)
            )
            or 0
        )
        return CollectionPublic(
            id=col.id,
            user_id=col.user_id,
            name=col.name,
            description=col.description,
            paper_count=int(count),
            created_at=col.created_at,
            updated_at=col.updated_at,
        )

    def list_collections(self, user_id: str) -> list[CollectionPublic]:
        cols = self.db.scalars(
            select(CollectionORM)
            .where(CollectionORM.user_id == user_id)
            .order_by(CollectionORM.created_at.desc())
        ).all()
        return [self._to_public(c) for c in cols]

    def get_collection(self, user_id: str, collection_id: str) -> CollectionPublic:
        col = self._get_owned_collection(user_id, collection_id)
        return self._to_public(col)

    def create_collection(self, user_id: str, req: CollectionCreateRequest) -> CollectionPublic:
        col = CollectionORM(
            id=new_uuid7(),
            user_id=user_id,
            name=req.name.strip(),
            description=req.description.strip(),
        )
        self.db.add(col)
        self.db.commit()
        self.db.refresh(col)
        return self._to_public(col)

    def update_collection(
        self, user_id: str, collection_id: str, req: CollectionUpdateRequest
    ) -> CollectionPublic:
        col = self._get_owned_collection(user_id, collection_id)
        if req.name is not None:
            col.name = req.name.strip()
        if req.description is not None:
            col.description = req.description.strip()
        self.db.commit()
        self.db.refresh(col)
        return self._to_public(col)

    def delete_collection(self, user_id: str, collection_id: str) -> None:
        col = self._get_owned_collection(user_id, collection_id)
        self.db.delete(col)
        self.db.commit()

    def add_papers(
        self, user_id: str, collection_id: str, req: CollectionAddPapersRequest
    ) -> CollectionAddPapersResponse:
        col = self._get_owned_collection(user_id, collection_id)
        owned_ids = set(
            self.db.scalars(
                select(PaperORM.id).where(
                    PaperORM.user_id == user_id,
                    PaperORM.id.in_(req.paper_ids),
                )
            ).all()
        )
        if len(owned_ids) != len(set(req.paper_ids)):
            raise AppError("PAPER_NOT_FOUND", "包含不存在或无权访问的论文。", 404)

        existing_links = set(
            self.db.scalars(
                select(CollectionPaperORM.paper_id).where(
                    CollectionPaperORM.collection_id == col.id,
                    CollectionPaperORM.paper_id.in_(owned_ids),
                )
            ).all()
        )

        added = 0
        skipped = 0
        for pid in dict.fromkeys(req.paper_ids):
            if pid in existing_links:
                skipped += 1
                continue
            self.db.add(CollectionPaperORM(collection_id=col.id, paper_id=pid))
            added += 1

        self.db.commit()
        return CollectionAddPapersResponse(
            collection_id=col.id,
            added_count=added,
            skipped_count=skipped,
        )

    def remove_paper(self, user_id: str, collection_id: str, paper_id: str) -> None:
        col = self._get_owned_collection(user_id, collection_id)
        link = self.db.get(CollectionPaperORM, (col.id, paper_id))
        if link is None:
            raise AppError("PAPER_NOT_IN_COLLECTION", "该论文不在此课题中。", 404)
        self.db.delete(link)
        self.db.commit()
