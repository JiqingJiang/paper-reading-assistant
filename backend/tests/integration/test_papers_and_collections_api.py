"""Integration tests for PDF upload, dedup, validation, collections, and tenant isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import make_sample_pdf


def _register_and_headers(client: TestClient, email: str, name: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "password123", "display_name": name},
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_pdf_upload_validation_dedup_and_tenant_isolation(client: TestClient) -> None:
    h1 = _register_and_headers(client, "alice@lab.edu", "Alice")
    h2 = _register_and_headers(client, "bob@lab.edu", "Bob")

    valid_pdf = make_sample_pdf(pages=3, text_prefix="Attention Is All You Need")
    encrypted_pdf = make_sample_pdf(pages=1, encrypt_password="secret")
    too_many_pages_pdf = make_sample_pdf(pages=12)  # test_settings max_upload_pages=10
    fake_pdf = b"NOT A REAL PDF FILE"

    # Batch upload with valid + invalid files
    resp = client.post(
        "/api/papers",
        headers=h1,
        files=[
            ("files", ("attention.pdf", valid_pdf, "application/pdf")),
            ("files", ("fake.pdf", fake_pdf, "application/pdf")),
            ("files", ("locked.pdf", encrypted_pdf, "application/pdf")),
            ("files", ("huge.pdf", too_many_pages_pdf, "application/pdf")),
        ],
    )
    assert resp.status_code == 201
    results = {item["filename"]: item for item in resp.json()["results"]}
    assert results["attention.pdf"]["status"] == "created"
    assert results["attention.pdf"]["paper"]["page_count"] == 3
    assert results["fake.pdf"]["status"] == "rejected"
    assert results["fake.pdf"]["error_code"] == "INVALID_PDF_HEADER"
    assert results["locked.pdf"]["status"] == "rejected"
    assert results["locked.pdf"]["error_code"] == "ENCRYPTED_PDF"
    assert results["huge.pdf"]["status"] == "rejected"
    assert results["huge.pdf"]["error_code"] == "PDF_TOO_MANY_PAGES"

    paper_id = results["attention.pdf"]["paper"]["id"]

    # Duplicate upload by same user returns duplicate status
    dup = client.post(
        "/api/papers",
        headers=h1,
        files=[("files", ("attention_copy.pdf", valid_pdf, "application/pdf"))],
    )
    assert dup.status_code == 201
    assert dup.json()["results"][0]["status"] == "duplicate"
    assert dup.json()["results"][0]["paper"]["id"] == paper_id

    # Cross-user access must return 404 (not 403)
    assert client.get(f"/api/papers/{paper_id}", headers=h2).status_code == 404
    assert client.get(f"/api/papers/{paper_id}/file", headers=h2).status_code == 404
    assert client.delete(f"/api/papers/{paper_id}", headers=h2).status_code == 404

    # Owner can download PDF, update metadata, and check status
    file_resp = client.get(f"/api/papers/{paper_id}/file", headers=h1)
    assert file_resp.status_code == 200
    assert file_resp.content.startswith(b"%PDF-")

    patch_resp = client.patch(
        f"/api/papers/{paper_id}",
        headers=h1,
        json={"title": "Attention Is All You Need", "year": 2017, "tags": ["Transformer", "NLP"]},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["year"] == 2017
    assert patch_resp.json()["tags"] == ["Transformer", "NLP"]

    # Collection workflow + tenant isolation
    col = client.post(
        "/api/collections",
        headers=h1,
        json={"name": "大模型基础", "description": "Transformer 与扩展律"},
    )
    assert col.status_code == 201
    col_id = col.json()["id"]

    add_resp = client.post(
        f"/api/collections/{col_id}/papers",
        headers=h1,
        json={"paper_ids": [paper_id]},
    )
    assert add_resp.status_code == 200
    assert add_resp.json()["added_count"] == 1

    # Filter papers by collection_id & tag
    listed = client.get(f"/api/papers?collection_id={col_id}&tag=NLP", headers=h1)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    # Bob cannot see Alice's collection
    assert client.get(f"/api/collections/{col_id}", headers=h2).status_code == 404
