"""Shared pytest fixtures for PaperLens backend tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pymupdf
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.api.deps import get_app_settings
from app.config import Settings
from app.db.session import init_db_engine, reset_db_engine
from app.indexing.indexer import reset_vector_store
from app.main import create_app


def make_sample_pdf(
    pages: int = 2,
    text_prefix: str = "PaperLens Sample Paper",
    encrypt_password: str | None = None,
) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), f"{text_prefix} - Page {i + 1}")
    if encrypt_password:
        raw = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw=encrypt_password,
            owner_pw=encrypt_password,
        )
    else:
        raw = doc.tobytes()
    doc.close()
    return raw


def run_alembic_upgrade(database_url: str) -> None:
    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    db_path = tmp_path / "test.db"
    data_dir = tmp_path / "data"
    return Settings(
        app_env="test",
        app_embedded_worker=False,
        secret_key="test-secret-key-at-least-32-bytes-long",
        database_url=f"sqlite:///{db_path}",
        data_dir=data_dir,
        qdrant_mode="embedded",
        qdrant_path=tmp_path / "qdrant",
        registration_mode="open",
        max_upload_size_mb=5,
        max_upload_pages=10,
    )


@pytest.fixture
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    run_alembic_upgrade(test_settings.database_url)
    init_db_engine(test_settings)
    app = create_app(test_settings)
    app.dependency_overrides[get_app_settings] = lambda: test_settings
    with TestClient(app) as tc:
        yield tc
    reset_vector_store()
    reset_db_engine()
