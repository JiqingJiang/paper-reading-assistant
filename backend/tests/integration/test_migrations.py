"""Alembic migration verification on SQLite (and PostgreSQL when TEST_PG_URL is set)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import inspect

from app.db.session import build_engine
from tests.conftest import run_alembic_upgrade

EXPECTED_TABLES = {
    "users",
    "invite_codes",
    "papers",
    "collections",
    "collection_papers",
    "chunks",
    "embedding_cache",
    "references_",
    "paper_cards",
    "chat_sessions",
    "chat_messages",
    "qa_traces",
    "feedback",
    "comparison_tables",
    "review_drafts",
    "notes",
    "jobs",
    "usage_daily",
    "model_settings",
    "eval_runs",
    "eval_items",
}


def test_alembic_upgrade_sqlite_from_empty(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'fresh.db'}"
    run_alembic_upgrade(db_url)
    engine = build_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables)
    finally:
        engine.dispose()


@pytest.mark.skipif(not os.getenv("TEST_PG_URL"), reason="TEST_PG_URL not configured")
def test_alembic_upgrade_postgres_from_empty() -> None:
    pg_url = os.environ["TEST_PG_URL"]
    run_alembic_upgrade(pg_url)
    engine = build_engine(pg_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables)
    finally:
        engine.dispose()
