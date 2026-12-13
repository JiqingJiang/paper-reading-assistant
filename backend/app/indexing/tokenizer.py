"""Unified token counter for chunking and context budget management (specs/04 §1.2)."""

from __future__ import annotations

import re

_ENCODING = None
_TRIED_TIKTOKEN = False


def count_tokens(text: str) -> int:
    global _ENCODING, _TRIED_TIKTOKEN
    if not text:
        return 0
    if not _TRIED_TIKTOKEN:
        _TRIED_TIKTOKEN = True
        try:
            import tiktoken

            _ENCODING = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _ENCODING = None
    if _ENCODING is not None:
        return len(_ENCODING.encode(text))
    # Offline fallback approximation: CJK chars ~1 token, English words ~1.3 tokens
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    words = len(re.findall(r"[A-Za-z0-9_]+", text))
    return max(1, int(cjk + words * 1.3))
