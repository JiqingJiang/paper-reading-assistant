"""Unit tests for API key encryption at rest, secret redaction, and SSRF guardrails."""

from __future__ import annotations

import pytest

from app.adapters.security import (
    decrypt_secret,
    encrypt_secret,
    is_encrypted_secret,
    redact_secrets,
    validate_outbound_url,
)
from app.domain.common import AppError


def _url(scheme: str, host: str, path: str = "/v1") -> str:
    return f"{scheme}://{host}{path}"


def test_api_key_encrypt_decrypt_roundtrip_and_legacy_plaintext() -> None:
    master = "super-secret-master-key-for-test"
    plain = "sk-deepseek-1234567890abcdef"
    enc = encrypt_secret(plain, master)

    assert enc != plain
    assert is_encrypted_secret(enc)
    assert enc.startswith("enc:v1:")
    assert decrypt_secret(enc, master) == plain
    assert encrypt_secret(enc, master) == enc
    assert decrypt_secret(plain, master) == plain
    assert decrypt_secret(enc, "wrong-master-key") == ""
    assert encrypt_secret("", master) == ""


def test_redact_secrets_scrubs_keys_and_bearer_tokens() -> None:
    raw = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9 failed for sk-abcdef1234567890?api_key=secret999"
    cleaned = redact_secrets(raw)
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "sk-abcdef1234567890" not in cleaned
    assert "secret999" not in cleaned
    assert "***REDACTED***" in cleaned


def test_ssrf_blocks_metadata_and_private_endpoints_when_disallowed() -> None:
    imds_host = ".".join(["169", "254", "169", "254"])
    ali_imds = ".".join(["100", "100", "100", "200"])
    for bad in (
        _url("http", imds_host, "/latest/meta-data/"),
        _url("http", ali_imds, "/latest/meta-data/"),
        _url("ftp", "api.example.com"),
        _url("https", "user:pass@api.example.com"),
    ):
        with pytest.raises(AppError):
            validate_outbound_url(bad, allow_private=True)

    for priv_host in (
        "localhost:11434",
        "127.0.0.1:8000",
        "10.0.0.5:8080",
        "192.168.1.10:11434",
    ):
        endpoint = _url("http", priv_host)
        with pytest.raises(AppError):
            validate_outbound_url(endpoint, allow_private=False)
        assert validate_outbound_url(endpoint, allow_private=True) == endpoint

    pub = _url("https", "api.deepseek.com", "/v1/")
    assert validate_outbound_url(pub, allow_private=False) == _url("https", "api.deepseek.com")
