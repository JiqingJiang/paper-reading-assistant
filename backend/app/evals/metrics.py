"""Statistical evaluation metrics: Recall@k, MRR, nDCG, F1, Bootstrap CI, Paired Test & Cohen's Kappa."""

from __future__ import annotations

import math
import random
from collections import Counter

from app.indexing.sparse import tokenize_multilingual


def token_f1(pred: str, gold: str) -> float:
    p_toks = tokenize_multilingual(pred)
    g_toks = tokenize_multilingual(gold)
    if not p_toks or not g_toks:
        return 0.0
    common = sum((Counter(p_toks) & Counter(g_toks)).values())
    if common == 0:
        return 0.0
    prec = common / len(p_toks)
    rec = common / len(g_toks)
    return round(2 * prec * rec / (prec + rec), 4)


def recall_at_k(retrieved_texts: list[str], gold_evidence: str, k: int = 8) -> float:
    if not gold_evidence:
        return 1.0
    g_low = gold_evidence.lower()
    return 1.0 if any(g_low in t.lower() for t in retrieved_texts[:k]) else 0.0


def mrr_score(retrieved_texts: list[str], gold_evidence: str) -> float:
    if not gold_evidence:
        return 1.0
    g_low = gold_evidence.lower()
    for idx, t in enumerate(retrieved_texts, start=1):
        if g_low in t.lower():
            return round(1.0 / idx, 4)
    return 0.0


def ndcg_at_k(retrieved_texts: list[str], gold_evidence: str, k: int = 8) -> float:
    if not gold_evidence:
        return 1.0
    g_low = gold_evidence.lower()
    for idx, t in enumerate(retrieved_texts[:k], start=1):
        if g_low in t.lower():
            return round(1.0 / math.log2(idx + 1), 4)
    return 0.0


def bootstrap_ci(
    values: list[float], *, n_resamples: int = 500, alpha: float = 0.05, seed: int = 42
) -> tuple[float, float, float]:
    """Return `(mean, ci_low, ci_high)` via non-parametric bootstrap."""
    if not values:
        return 0.0, 0.0, 0.0
    mean_v = sum(values) / len(values)
    if len(values) == 1:
        return round(mean_v, 4), round(mean_v, 4), round(mean_v, 4)
    rng = random.Random(seed)
    n = len(values)
    means: list[float] = []
    for _ in range(n_resamples):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    lo_idx = int((alpha / 2.0) * n_resamples)
    hi_idx = min(n_resamples - 1, int((1.0 - alpha / 2.0) * n_resamples))
    return round(mean_v, 4), round(means[lo_idx], 4), round(means[hi_idx], 4)


def paired_bootstrap_pvalue(
    scores_a: list[float], scores_b: list[float], *, n_resamples: int = 1000, seed: int = 42
) -> float:
    """Two-sided paired bootstrap test p-value for H0: mean(B) == mean(A)."""
    n = min(len(scores_a), len(scores_b))
    if n == 0:
        return 1.0
    diffs = [scores_b[i] - scores_a[i] for i in range(n)]
    obs = sum(diffs) / n
    if obs == 0.0:
        return 1.0
    centered = [d - obs for d in diffs]
    rng = random.Random(seed)
    extreme = 0
    for _ in range(n_resamples):
        sample_mean = sum(centered[rng.randrange(n)] for _ in range(n)) / n
        if abs(sample_mean) >= abs(obs):
            extreme += 1
    return round((extreme + 1) / (n_resamples + 1), 4)


def cohens_kappa(y_human: list[int], y_judge: list[int]) -> float:
    """Compute Cohen's kappa for judge-vs-human calibration (specs/09 §4.7)."""
    n = min(len(y_human), len(y_judge))
    if n == 0:
        return 0.0
    po = sum(1 for i in range(n) if y_human[i] == y_judge[i]) / n
    c_h = Counter(y_human[:n])
    c_j = Counter(y_judge[:n])
    labels = set(c_h.keys()) | set(c_j.keys())
    pe = sum((c_h[lbl] / n) * (c_j[lbl] / n) for lbl in labels)
    if pe >= 1.0:
        return 1.0
    return round((po - pe) / (1.0 - pe), 4)


def citation_precision_score(cited_ids: list[int], supported_ids: set[int]) -> float:
    """Fraction of cited evidence IDs that are verified as supported/partial."""
    unique_cited = set(cited_ids)
    if not unique_cited:
        return 0.0
    hits = sum(1 for cid in unique_cited if cid in supported_ids)
    return round(hits / len(unique_cited), 4)


def citation_recall_score(cited_texts: list[str], gold_evidences: list[str]) -> float:
    """Fraction of gold evidence snippets actually covered by cited evidences."""
    clean_gold = [g.strip().lower() for g in gold_evidences if g and g.strip()]
    if not clean_gold:
        return 1.0
    if not cited_texts:
        return 0.0
    lowered = [t.lower() for t in cited_texts]
    hits = sum(1 for g in clean_gold if any(g in t for t in lowered))
    return round(hits / len(clean_gold), 4)


def citation_locate_rate(locate_statuses: list[str]) -> float:
    """Fraction of citations successfully located (exact/fuzzy or fallback) on PDF pages."""
    if not locate_statuses:
        return 0.0
    located = sum(1 for st in locate_statuses if st in ("located", "fallback"))
    return round(located / len(locate_statuses), 4)


def answer_citation_gap(answer_correctness: float, citation_support: float) -> float:
    """Positive gap flags 'right answer, wrong/unsupported citation' risk."""
    return round(max(0.0, answer_correctness - citation_support), 4)
