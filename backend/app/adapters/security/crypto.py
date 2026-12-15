"""Authenticated symmetric encryption (Fernet) for stored API keys and log redaction."""

from __future__ import annotations

import base64
import hashlib
import re

from cryptography.fernet import Fernet, InvalidToken

_ENC_PREFIX = "enc:v1:"

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # OpenAI / DeepSeek / Anthropic / DashScope style keys
    (re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,})\b"), "sk-***REDACTED***"),
    # Bearer tokens in headers or error messages
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE), r"\1***REDACTED***"),
    # Generic key/token query parameters
    (
        re.compile(r"([?&](?:api_key|key|token|secret)=)[^&\s]+", re.IGNORECASE),
        r"\1***REDACTED***",
    ),
)


def _derive_fernet(master_secret: str) -> Fernet:
    """Derive a deterministic 32-byte URL-safe base64 Fernet key from master_secret."""
    seed = (master_secret or "paperlens-default-key").encode("utf-8")
    digest = hashlib.sha256(b"paperlens:api-key-enc:v1:" + seed).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def is_encrypted_secret(value: str) -> bool:
    return bool(value) and value.startswith(_ENC_PREFIX)


def encrypt_secret(plaintext: str, master_secret: str) -> str:
    """Encrypt a plaintext API key into `enc:v1:<fernet-token>`.

    Empty strings remain empty; already-encrypted values are returned as-is.
    """
    raw = (plaintext or "").strip()
    if not raw:
        return ""
    if is_encrypted_secret(raw):
        return raw
    token = _derive_fernet(master_secret).encrypt(raw.encode("utf-8")).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_secret(stored: str, master_secret: str) -> str:
    """Decrypt a stored API key. Transparently supports legacy plaintext values."""
    raw = (stored or "").strip()
    if not raw:
        return ""
    if not is_encrypted_secret(raw):
        return raw
    token = raw[len(_ENC_PREFIX) :]
    try:
        return _derive_fernet(master_secret).decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        # Master secret rotated or corrupted ciphertext; fail closed instead of leaking ciphertext
        return ""


def redact_secrets(text: str) -> str:
    """Scrub API keys, bearer tokens, and secret query parameters from logs/errors."""
    if not text:
        return ""
    redacted = text
    for pattern, repl in _SECRET_PATTERNS:
        redacted = pattern.sub(repl, redacted)
    return redacted
