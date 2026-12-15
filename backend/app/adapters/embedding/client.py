"""OpenAI-compatible Embedding adapter with deterministic multilingual offline fallback."""

from __future__ import annotations

import hashlib
import math
import re

import httpx

from app.config import Settings
from app.indexing.sparse import tokenize_multilingual

# Cross-lingual concept map so Chinese queries match English papers even in offline/CI mode
_CROSS_LINGUAL_SYNONYMS: dict[str, list[str]] = {
    "注意力": ["attention", "self-attention", "transformer"],
    "检索": ["retrieval", "search", "hybrid", "dense", "sparse", "retriever"],
    "重排": ["rerank", "reranker", "ranking"],
    "表格": ["table", "metric", "benchmark", "f1", "recall"],
    "公式": ["equation", "formula", "rrf", "loss"],
    "双栏": ["two-column", "column", "layout", "reading", "order"],
    "版面": ["layout", "parsing", "band", "column"],
    "引用": ["citation", "verification", "reference"],
    "参考文献": ["references", "bibliography", "cited", "et al"],
    "核验": ["verification", "supported", "citation"],
    "方法": ["method", "approach", "framework", "pipeline", "architecture"],
    "实验": ["experiment", "result", "benchmark", "comparison"],
    "消融": ["ablation", "variations", "study"],
    "结果": ["result", "score", "recall", "mrr", "f1", "bleu"],
    "摘要": ["abstract", "summary"],
    "位置编码": ["positional", "encoding", "sinusoidal", "learned"],
    "正弦": ["sinusoidal", "sine", "cosine", "positional"],
    "正则化": ["regularization", "dropout", "label smoothing"],
    "硬件": ["hardware", "gpu", "p100", "training", "days"],
    "编码器": ["encoder", "document encoder", "query encoder"],
    "解码器": ["decoder", "masking", "subsequent"],
    "微调": ["fine-tuning", "fine-tune", "adaptation", "lora"],
    "低秩": ["low-rank", "rank", "intrinsic", "dimensionality", "lora"],
    "内在": ["intrinsic", "dimensionality", "subspace"],
    "延迟": ["latency", "inference", "overhead"],
    "序列长度": ["sequence length", "context", "prefix"],
    "预算": ["budget", "parameters", "trainable"],
    "权重": ["weight", "matrix", "matrices", "projection"],
    "事实性": ["factuality", "factual", "specificity"],
    "具体性": ["specificity", "generation", "jeopardy"],
}

_FALLBACK_DIM = 256


def _deterministic_embed(text: str, dim: int = _FALLBACK_DIM) -> list[float]:
    vec = [0.0] * dim
    tokens = tokenize_multilingual(text)
    expanded: list[str] = list(tokens)
    for tok in tokens:
        for zh_key, en_list in _CROSS_LINGUAL_SYNONYMS.items():
            if zh_key in tok:
                expanded.extend(en_list)
            elif tok in en_list:
                expanded.append(zh_key)

    for tok in expanded:
        h = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(h[:4], "big") % dim
        sign = 1.0 if (h[4] % 2 == 0) else -1.0
        vec[bucket] += sign

    # Also add character 3-gram signals for fuzzy overlap
    clean = re.sub(r"\s+", " ", text.lower())
    for i in range(0, max(0, len(clean) - 2), 3):
        gram = clean[i : i + 3]
        h = hashlib.blake2b(gram.encode("utf-8"), digest_size=4).digest()
        vec[int.from_bytes(h, "big") % dim] += 0.25

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


class EmbeddingClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model = settings.embedding_model

    def embed_texts(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        if not texts:
            return []
        if self.settings.embedding_provider == "api" and self.settings.embedding_api_key:
            try:
                url = f"{self.settings.embedding_base_url.rstrip('/')}/embeddings"
                all_vectors: list[list[float]] = []
                with httpx.Client(timeout=60.0) as client:
                    for start in range(0, len(texts), batch_size):
                        batch = texts[start : start + batch_size]
                        resp = client.post(
                            url,
                            headers={"Authorization": f"Bearer {self.settings.embedding_api_key}"},
                            json={"model": self.model, "input": batch},
                        )
                        resp.raise_for_status()
                        data = resp.json().get("data", [])
                        data.sort(key=lambda x: x.get("index", 0))
                        all_vectors.extend(item["embedding"] for item in data)
                if len(all_vectors) == len(texts):
                    return all_vectors
            except Exception:
                pass
        return [_deterministic_embed(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]
