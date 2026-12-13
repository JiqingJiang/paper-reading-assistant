"""Rerank adapter supporting SiliconFlow/OpenAI-compatible API, `none` ablation, and offline fallback."""

from __future__ import annotations

import httpx

from app.adapters.embedding.client import _CROSS_LINGUAL_SYNONYMS
from app.config import Settings
from app.indexing.sparse import tokenize_multilingual


class RerankClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        if not documents:
            return []
        if self.settings.rerank_provider == "none":
            return [1.0 - idx * 0.01 for idx in range(len(documents))]

        if self.settings.rerank_provider == "api" and self.settings.rerank_api_key:
            try:
                url = f"{self.settings.rerank_base_url.rstrip('/')}/rerank"
                with httpx.Client(timeout=30.0) as client:
                    resp = client.post(
                        url,
                        headers={"Authorization": f"Bearer {self.settings.rerank_api_key}"},
                        json={
                            "model": self.settings.rerank_model,
                            "query": query,
                            "documents": documents,
                        },
                    )
                    resp.raise_for_status()
                    results = resp.json().get("results", [])
                    scores = [0.0] * len(documents)
                    for r in results:
                        idx = int(r["index"])
                        if 0 <= idx < len(scores):
                            scores[idx] = float(r.get("relevance_score", 0.0))
                    return scores
            except Exception:
                pass

        # Deterministic cross-lingual lexical+concept overlap scorer for offline/CI runs
        q_tokens = set(tokenize_multilingual(query))
        expanded_q = set(q_tokens)
        for t in q_tokens:
            for zh_k, en_list in _CROSS_LINGUAL_SYNONYMS.items():
                if zh_k in t:
                    expanded_q.update(en_list)
                elif t in en_list:
                    expanded_q.add(zh_k)

        scores = []
        for doc in documents:
            d_tokens = set(tokenize_multilingual(doc))
            if not expanded_q or not d_tokens:
                scores.append(0.0)
                continue
            overlap = len(expanded_q & d_tokens)
            # Normalized relevance score in [0, 1]
            score = min(0.98, overlap / max(2.0, min(len(expanded_q), 6.0)))
            scores.append(round(score, 4))
        return scores
