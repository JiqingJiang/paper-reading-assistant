"""Official RAGAS evaluation wrapper (Faithfulness, ResponseRelevancy, ContextPrecision, ContextRecall)."""

from __future__ import annotations

import math
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.adapters.embedding.client import EmbeddingClient
from app.config import Settings


class _LocalFallbackEmbeddings(Embeddings):
    """LangChain Embeddings adapter delegating to PaperLens EmbeddingClient."""

    def __init__(self, settings: Settings) -> None:
        self._client = EmbeddingClient(settings)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._client.embed_texts(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._client.embed_query(text)


def _clean_float(val: Any) -> float | None:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, 4)
    except (TypeError, ValueError):
        return None


def run_ragas_evaluation(
    samples: list[dict[str, Any]],
    *,
    settings: Settings,
    llm_model: str | None = None,
    llm_base_url: str | None = None,
    llm_api_key: str | None = None,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Run official `ragas.evaluate` on a list of QA samples.

    Each sample dict must contain:
      - `item_id`: str
      - `user_input`: str
      - `response`: str
      - `retrieved_contexts`: list[str]
      - `reference`: str
    """
    if not samples:
        return {"enabled": False, "reason": "no_answerable_samples", "summary": {}, "per_item": {}}

    api_key = (llm_api_key if llm_api_key is not None else settings.llm_api_key).strip()
    base_url = (llm_base_url or settings.llm_base_url).strip()
    model = (llm_model or settings.llm_model).strip()

    if not api_key:
        return {
            "enabled": False,
            "reason": "llm_api_key_not_configured",
            "summary": {},
            "per_item": {},
        }

    from ragas import EvaluationDataset, RunConfig, SingleTurnSample, evaluate
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import (
        Faithfulness,
        LLMContextPrecisionWithReference,
        LLMContextRecall,
        ResponseRelevancy,
    )

    chat_llm = ChatOpenAI(
        model=model,
        api_key=api_key,  # type: ignore[arg-type]
        base_url=base_url,
        temperature=0.0,
        timeout=90,
        max_retries=2,
    )
    ragas_llm = LangchainLLMWrapper(chat_llm)

    if settings.embedding_provider == "api" and settings.embedding_api_key:
        lc_emb: Embeddings = OpenAIEmbeddings(
            model=settings.embedding_model,
            api_key=settings.embedding_api_key,  # type: ignore[arg-type]
            base_url=settings.embedding_base_url,
        )
    else:
        lc_emb = _LocalFallbackEmbeddings(settings)
    ragas_emb = LangchainEmbeddingsWrapper(lc_emb)

    ds_samples = [
        SingleTurnSample(
            user_input=str(s["user_input"]),
            response=str(s["response"]),
            retrieved_contexts=[str(c) for c in (s.get("retrieved_contexts") or [])],
            reference=str(s.get("reference", "")),
        )
        for s in samples
    ]
    eval_ds = EvaluationDataset(samples=ds_samples)

    metrics_list = [
        Faithfulness(llm=ragas_llm),
        ResponseRelevancy(llm=ragas_llm, embeddings=ragas_emb),
        LLMContextPrecisionWithReference(llm=ragas_llm),
        LLMContextRecall(llm=ragas_llm),
    ]

    result = evaluate(
        dataset=eval_ds,
        metrics=metrics_list,
        run_config=RunConfig(timeout=120, max_retries=2, max_workers=max_workers),
        raise_exceptions=False,
        show_progress=False,
    )

    df = result.to_pandas()
    col_map = {
        "faithfulness": "faithfulness",
        "answer_relevancy": "answer_relevancy",
        "llm_context_precision_with_reference": "context_precision",
        "context_recall": "context_recall",
    }

    per_item: dict[str, dict[str, float | None]] = {}
    agg_buckets: dict[str, list[float]] = {v: [] for v in col_map.values()}

    for idx, sample in enumerate(samples):
        item_scores: dict[str, float | None] = {}
        row = df.iloc[idx] if idx < len(df) else None
        for df_col, out_key in col_map.items():
            raw = row[df_col] if (row is not None and df_col in df.columns) else None
            val = _clean_float(raw)
            item_scores[out_key] = val
            if val is not None:
                agg_buckets[out_key].append(val)
        per_item[str(sample["item_id"])] = item_scores

    summary: dict[str, float | None] = {
        k: (round(sum(vals) / len(vals), 4) if vals else None) for k, vals in agg_buckets.items()
    }
    return {
        "enabled": True,
        "judge_model": model,
        "summary": summary,
        "per_item": per_item,
    }
