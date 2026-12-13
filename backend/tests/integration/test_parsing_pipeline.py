"""Integration tests for ParsingPipeline over all D1–D8 fixture PDFs (specs/03 §8)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.session import get_session_factory
from app.domain.document import BlockType, ParseOptions
from app.parsing.pipeline import ParsingPipeline
from app.workers.main import WorkerRunner

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "pdfs"


def test_all_d1_to_d8_fixtures_parse_with_spec_assertions(tmp_path: Path) -> None:
    settings = Settings(app_env="test", data_dir=tmp_path / "data")
    pipeline = ParsingPipeline(settings)

    # D1: English two-column
    d1 = pipeline.parse_pdf("d1", FIXTURES_DIR / "D1_en_two_column.pdf")
    active_d1 = sorted([b for b in d1.blocks if b.order >= 0], key=lambda x: x.order)
    assert all(
        b.type not in {BlockType.PAGE_HEADER, BlockType.PAGE_FOOTER, BlockType.PAGE_NUMBER}
        for b in active_d1
    )
    d1_texts = " ".join(b.text for b in active_d1)
    assert d1_texts.index("LEFT_COL_END") < d1_texts.index("RIGHT_COL_START")
    assert len(d1.references) >= 1

    # D2: English single-column
    d2 = pipeline.parse_pdf("d2", FIXTURES_DIR / "D2_en_single_column.pdf")
    assert d2.metadata.arxiv_id == "2501.01234v1"

    # D3: Mixed single/double columns
    d3 = pipeline.parse_pdf("d3", FIXTURES_DIR / "D3_mixed_columns.pdf")
    d3_text = " ".join(
        b.text for b in sorted([b for b in d3.blocks if b.order >= 0], key=lambda x: x.order)
    )
    assert (
        d3_text.index("TOP_LEFT_BAND")
        < d3_text.index("TOP_RIGHT_BAND")
        < d3_text.index("BOT_LEFT_BAND")
        < d3_text.index("BOT_RIGHT_BAND")
    )

    # D4: Chinese journal with bilingual titles and abstracts
    d4 = pipeline.parse_pdf("d4", FIXTURES_DIR / "D4_zh_journal.pdf")
    abstract_blocks = [b for b in d4.blocks if b.type == BlockType.ABSTRACT]
    assert len(abstract_blocks) >= 2
    assert d4.metadata.title is not None
    assert d4.metadata.title_alt is not None

    # D5: Chinese thesis with TOC page
    d5 = pipeline.parse_pdf("d5", FIXTURES_DIR / "D5_zh_thesis.pdf")
    assert any(b.type == BlockType.TOC for b in d5.blocks)

    # D6: Table-heavy paper
    d6 = pipeline.parse_pdf("d6", FIXTURES_DIR / "D6_table_heavy.pdf")
    tables = [b for b in d6.blocks if b.type == BlockType.TABLE]
    assert len(tables) == 1
    assert tables[0].table_html and "Hybrid + Rerank" in tables[0].table_html
    assert tables[0].table_cells and len(tables[0].table_cells) == 4

    # D7: Scanned OCR PDF
    d7 = pipeline.parse_pdf("d7", FIXTURES_DIR / "D7_scanned_ocr.pdf")
    assert d7.pages[0].is_ocr is True
    assert any(b.text.strip() for b in d7.blocks if b.order >= 0)

    # D8: Formula-heavy PDF
    d8 = pipeline.parse_pdf("d8", FIXTURES_DIR / "D8_formula_heavy.pdf")
    assert any(b.type == BlockType.EQUATION for b in d8.blocks)

    # Baseline tier works for ablation
    d1_base = pipeline.parse_pdf(
        "d1-base",
        FIXTURES_DIR / "D1_en_two_column.pdf",
        options=ParseOptions(tier="baseline"),
    )
    assert d1_base.parser == "pymupdf_baseline"


def test_upload_worker_parse_and_api_endpoints(client: TestClient, test_settings: Settings) -> None:
    r = client.post(
        "/api/auth/register",
        json={"email": "reader@lab.edu", "password": "password123", "display_name": "Reader"},
    )
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    pdf_bytes = (FIXTURES_DIR / "D6_table_heavy.pdf").read_bytes()
    up = client.post(
        "/api/papers",
        headers=headers,
        files=[("files", ("D6_table_heavy.pdf", pdf_bytes, "application/pdf"))],
    )
    paper_id = up.json()["results"][0]["paper"]["id"]

    # Process the queued parse job via WorkerRunner
    runner = WorkerRunner(get_session_factory(), test_settings)
    assert runner.process_one() is True

    # Verify /status, /parsed, /quality, /pages/0/image
    st = client.get(f"/api/papers/{paper_id}/status", headers=headers)
    assert st.status_code == 200
    assert st.json()["status"] == "ready"
    assert st.json()["quality_score"] is not None

    parsed = client.get(f"/api/papers/{paper_id}/parsed", headers=headers)
    assert parsed.status_code == 200
    assert len(parsed.json()["pages"]) == 1
    assert any(b["type"] == "table" for b in parsed.json()["blocks"])

    qual = client.get(f"/api/papers/{paper_id}/quality", headers=headers)
    assert qual.status_code == 200
    assert qual.json()["pages"] == 1

    img = client.get(f"/api/papers/{paper_id}/pages/0/image", headers=headers)
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/png"
