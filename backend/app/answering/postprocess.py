"""Sentence splitting, citation parsing, invalid citation removal & factual sentence detection (specs/05 §1.4)."""

from __future__ import annotations

import re

from app.domain.citation import AnswerSentence

_CIT_RE = re.compile(r"\[(\d+)\]")
_FACTUAL_HINT_RE = re.compile(
    r"(\d+(?:\.\d+)?%?|[A-Z][a-zA-Z0-9-]{2,}|提出|采用|实验|表明|达到|优于|显著|propose|achieve|outperform|show|table|figure)",
    re.IGNORECASE,
)
_NON_FACTUAL_PREFIXES = (
    "〔通用知识〕",
    "〔批判推演〕",
    "〔延伸假设〕",
    "〔研究启发〕",
    "【遗漏/缺陷分析】",
    "【缺失/缺陷分析】",
)
_LEADING_MD_RE = re.compile(r"^(?:[-*+]\s+|\d+\.\s+|#+\s+|\*\*|__|\s)+")


def split_sentences(text: str) -> list[str]:
    """Split Chinese/English markdown answer into sentences while preserving decimals and `et al.`."""
    if not text or not text.strip():
        return []

    protected = (
        text.replace("et al.", "et al<DOT>")
        .replace("Fig.", "Fig<DOT>")
        .replace("e.g.", "e<DOT>g<DOT>")
        .replace("i.e.", "i<DOT>e<DOT>")
    )
    # Protect decimal numbers like 92.3
    protected = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", protected)

    chunks: list[str] = []
    sent_pattern = re.compile(r"[^。！？!?\.\n]+(?:[。！？!?\.](?:\s*\[\d+\])*|$)")
    for para in re.split(r"\n+", protected):
        p = para.strip()
        if not p:
            continue
        for match in sent_pattern.finditer(p):
            s = match.group(0).replace("<DOT>", ".").strip()
            if s:
                chunks.append(s)
    return chunks


def parse_answer_sentences(
    answer_text: str,
    valid_evidence_ids: set[int],
) -> tuple[str, list[AnswerSentence], int]:
    """Parse sentences, strip out-of-range `[n]` citations, and count invalid citations."""
    invalid_count = 0

    def _clean_cit(match: re.Match[str]) -> str:
        nonlocal invalid_count
        num = int(match.group(1))
        if num in valid_evidence_ids:
            return match.group(0)
        invalid_count += 1
        return ""

    cleaned_answer = _CIT_RE.sub(_clean_cit, answer_text)
    raw_sentences = split_sentences(cleaned_answer)
    sentences: list[AnswerSentence] = []
    for idx, sent in enumerate(raw_sentences):
        cits = [int(m) for m in _CIT_RE.findall(sent)]
        normalized = _LEADING_MD_RE.sub("", sent).strip()
        is_analytical_or_general = any(
            normalized.startswith(prefix) for prefix in _NON_FACTUAL_PREFIXES
        )
        is_factual = (not is_analytical_or_general) and bool(cits or _FACTUAL_HINT_RE.search(sent))
        sentences.append(
            AnswerSentence(
                idx=idx,
                text=sent,
                citation_ids=list(dict.fromkeys(cits)),
                is_factual=is_factual,
            )
        )
    return cleaned_answer, sentences, invalid_count
