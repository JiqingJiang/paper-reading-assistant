"""Chinese (jieba) + English BM25 sparse vector encoder for Qdrant hybrid search (specs/04 §2)."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

import jieba

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")
_EN_STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "to",
    "in",
    "on",
    "for",
    "and",
    "or",
    "is",
    "are",
    "was",
    "were",
    "be",
    "by",
    "with",
    "as",
    "at",
    "from",
    "that",
    "this",
    "it",
    "we",
    "our",
}
_ZH_STOPWORDS = {"的", "了", "在", "是", "和", "与", "对", "中", "为", "等", "及", "以"}
_VOCAB_MOD = 2**20  # 1M sparse feature buckets


def tokenize_multilingual(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _TOKEN_RE.findall(text):
        if match[0].isascii():
            w = match.lower()
            if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
            if w and w not in _EN_STOPWORDS:
                tokens.append(w)
        else:
            for seg in jieba.cut(match):
                s = seg.strip()
                if s and s not in _ZH_STOPWORDS:
                    tokens.append(s)
    return tokens


def _term_to_idx(term: str) -> int:
    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=4).digest()
    return int.from_bytes(digest, "big") % _VOCAB_MOD


def encode_sparse_bm25(text: str) -> tuple[list[int], list[float]]:
    """Return `(indices, values)` sparse vector suitable for Qdrant `SparseVector`."""
    tokens = tokenize_multilingual(text)
    if not tokens:
        return [0], [0.0]
    counts = Counter(tokens)
    k1 = 1.5
    idx_weights: dict[int, float] = {}
    for term, tf in counts.items():
        idx = _term_to_idx(term)
        weight = ((k1 + 1.0) * tf) / (k1 + tf)
        idx_weights[idx] = idx_weights.get(idx, 0.0) + round(weight, 4)

    # Normalize lightly to stabilize inner product scale
    norm = math.sqrt(sum(v * v for v in idx_weights.values())) or 1.0
    sorted_items = sorted(idx_weights.items())
    indices = [k for k, _ in sorted_items]
    values = [round(v / norm, 5) for _, v in sorted_items]
    return indices, values
