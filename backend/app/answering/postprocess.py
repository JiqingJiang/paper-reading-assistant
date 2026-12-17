"""Sentence splitting, citation parsing, invalid citation removal & factual sentence detection (specs/05 §1.4)."""

from __future__ import annotations

import re

from app.domain.citation import AnswerSentence

_CIT_GROUP_RE = re.compile(r"\[(\d+(?:\s*[,，、]\s*\d+)*)\]")
_PSEUDO_CIT_RE = re.compile(r"\s*\[(?:表格工具结果|安全计算结果|工具结果|计算结果)\]")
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


def split_sentences_with_blocks(text: str) -> list[tuple[str, int]]:
    """Split Chinese/English markdown answer into `(sentence, block_idx)` pairs."""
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

    chunks: list[tuple[str, int]] = []
    sent_pattern = re.compile(
        r"[^。！？!?\.\n]+(?:[。！？!?\.](?:\s*\[\d+(?:\s*[,，、]\s*\d+)*\])*|$)"
    )
    block_idx = 0
    for para in re.split(r"\n+", protected):
        p = para.strip()
        if not p:
            continue
        matched_any = False
        for match in sent_pattern.finditer(p):
            s = match.group(0).replace("<DOT>", ".").strip()
            if s:
                chunks.append((s, block_idx))
                matched_any = True
        if matched_any:
            block_idx += 1
    return chunks


def split_sentences(text: str) -> list[str]:
    """Split Chinese/English markdown answer into sentences while preserving decimals and `et al.`."""
    return [s for s, _ in split_sentences_with_blocks(text)]


def parse_answer_sentences(
    answer_text: str,
    valid_evidence_ids: set[int],
) -> tuple[str, list[AnswerSentence], int]:
    """Parse sentences, strip out-of-range `[n]` & pseudo tool tags, and count invalid citations."""
    invalid_count = 0

    def _clean_cit_group(match: re.Match[str]) -> str:
        nonlocal invalid_count
        raw_nums = [int(n) for n in re.findall(r"\d+", match.group(1))]
        kept_nums: list[int] = []
        for num in raw_nums:
            if num in valid_evidence_ids:
                kept_nums.append(num)
            else:
                invalid_count += 1
        if not kept_nums:
            return ""
        if len(kept_nums) == len(raw_nums):
            return match.group(0)
        return "".join(f"[{n}]" for n in dict.fromkeys(kept_nums))

    cleaned_answer = _PSEUDO_CIT_RE.sub("", answer_text)
    cleaned_answer = _CIT_GROUP_RE.sub(_clean_cit_group, cleaned_answer)
    raw_sentences = split_sentences_with_blocks(cleaned_answer)
    sentences: list[AnswerSentence] = []
    for idx, (sent, block_idx) in enumerate(raw_sentences):
        cits = [
            int(n) for grp in _CIT_GROUP_RE.findall(sent) for n in re.findall(r"\d+", grp)
        ]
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
                block_idx=block_idx,
            )
        )
    return cleaned_answer, sentences, invalid_count
