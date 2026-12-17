"""Batch citation verifier with LLM JSON mode, offline entailment fallback, and span-level aggregation."""

from __future__ import annotations

import json
import re
from typing import Any

from app.adapters.llm.client import LLMClient
from app.config import Settings
from app.domain.chunk import RetrievedChunk
from app.domain.citation import AnswerSentence, SentenceVerdict, VerdictLabel
from app.indexing.sparse import tokenize_multilingual
from app.prompts.loader import load_prompt

_VERDICT_SEVERITY: dict[VerdictLabel, int] = {
    "unsupported": 4,
    "partial": 3,
    "supported": 2,
    "unverified": 1,
    "uncited": 1,
    "not_required": 0,
}

_DEFAULT_LLM_CONFIDENCE: dict[str, float] = {
    "supported": 0.92,
    "partial": 0.62,
    "unsupported": 0.18,
    "unverified": 0.50,
}


def _best_matching_quote(sentence: str, evidence_text: str) -> str:
    """Find the most overlapping contiguous span (<= 140 chars) from evidence_text."""
    s_toks = set(tokenize_multilingual(sentence))
    ev_sents = [x.strip() for x in re.split(r"(?<=[。！？.!?\n])\s*", evidence_text) if x.strip()]
    if not ev_sents:
        return evidence_text[:120].strip()

    best = ev_sents[0]
    best_overlap = -1
    for cand in ev_sents:
        c_toks = set(tokenize_multilingual(cand))
        ov = len(s_toks & c_toks)
        if ov > best_overlap:
            best_overlap = ov
            best = cand
    return best[:140].strip()


def _build_block_citations(sentences: list[AnswerSentence]) -> dict[int, list[int]]:
    """Collect deduplicated citation IDs per Markdown block (`block_idx`)."""
    block_cits: dict[int, list[int]] = {}
    for s in sentences:
        if s.citation_ids:
            existing = block_cits.setdefault(s.block_idx, [])
            for cid in s.citation_ids:
                if cid not in existing:
                    existing.append(cid)
    return block_cits


def aggregate_citation_verdicts(
    sentences: list[AnswerSentence],
    verdicts: list[SentenceVerdict],
) -> dict[int, dict[str, Any]]:
    """Aggregate sentence-level verdicts onto each 1-based citation ID `[n]`.

    Uses conservative severity precedence (`unsupported > partial > supported > unverified`)
    and respects block-level citation inheritance so any unsupported usage of a citation
    surfaces clearly on that badge.
    """
    verdict_by_idx = {v.sentence_idx: v for v in verdicts}
    block_cits = _build_block_citations(sentences)
    agg: dict[int, dict[str, Any]] = {}

    for sent in sentences:
        v = verdict_by_idx.get(sent.idx)
        if v is None or v.label in ("not_required", "uncited"):
            continue
        quotes_map: dict[int, str] = {}
        for q_item in v.quotes:
            try:
                eid = int(q_item.get("evidence", 0))
            except (TypeError, ValueError):
                eid = 0
            qt = str(q_item.get("quote", "")).strip()
            if eid and qt and eid not in quotes_map:
                quotes_map[eid] = qt

        effective_cits = sent.citation_ids or block_cits.get(sent.block_idx, [])
        for cid in effective_cits:
            cur = agg.get(cid)
            v_sev = _VERDICT_SEVERITY.get(v.label, 1)
            quote = quotes_map.get(cid, "")
            if cur is None:
                agg[cid] = {
                    "verdict_label": v.label,
                    "confidence": round(float(v.confidence), 3),
                    "aligned_quote": quote,
                    "failure_reason": v.reason if v.label in ("unsupported", "partial") else None,
                }
            else:
                cur_sev = _VERDICT_SEVERITY.get(cur["verdict_label"], 1)
                if v_sev > cur_sev:
                    cur["verdict_label"] = v.label
                    cur["confidence"] = round(float(v.confidence), 3)
                    if v.reason:
                        cur["failure_reason"] = v.reason
                elif v_sev == cur_sev:
                    cur["confidence"] = round(min(float(cur["confidence"]), float(v.confidence)), 3)
                if not cur["aligned_quote"] and quote:
                    cur["aligned_quote"] = quote

    return agg


class CitationVerifier:
    def __init__(self, settings: Settings, llm_client: LLMClient | None = None) -> None:
        self.settings = settings
        self.llm = llm_client or LLMClient(settings)

    def verify_sentences(
        self,
        sentences: list[AnswerSentence],
        evidences: list[RetrievedChunk],
    ) -> list[SentenceVerdict]:
        ev_map = {e.evidence_id: e for e in evidences}
        verdicts: list[SentenceVerdict] = []
        cited_batch: list[AnswerSentence] = []

        # Build block-level citation map so bullet/paragraph-level citations cover
        # preceding factual sentences in the same block while still verifying them.
        block_cits = _build_block_citations(sentences)

        effective_cits_map: dict[int, list[int]] = {}
        for s in sentences:
            eff_cits = s.citation_ids or block_cits.get(s.block_idx, [])
            effective_cits_map[s.idx] = eff_cits
            if not s.is_factual:
                verdicts.append(
                    SentenceVerdict(
                        sentence_idx=s.idx,
                        label="not_required",
                        quotes=[],
                        confidence=1.0,
                        verification_method="rule",
                    )
                )
            elif not eff_cits:
                verdicts.append(
                    SentenceVerdict(
                        sentence_idx=s.idx,
                        label="uncited",
                        quotes=[],
                        reason="事实陈述缺少原文引用",
                        confidence=0.0,
                        verification_method="rule",
                    )
                )
            else:
                cited_batch.append(s)

        if not cited_batch:
            verdicts.sort(key=lambda v: v.sentence_idx)
            return verdicts

        # Use dedicated Judge LLM if configured, otherwise reuse active runtime LLM client
        has_dedicated_judge = bool(self.settings.llm_judge_api_key.strip())
        use_llm_judge = has_dedicated_judge or self.llm.is_configured
        judge_client = LLMClient(self.settings) if has_dedicated_judge else self.llm
        judge_key = self.settings.llm_judge_api_key.strip() or None
        judge_url = (
            (self.settings.llm_judge_base_url or self.settings.llm_base_url)
            if has_dedicated_judge
            else None
        )
        judge_model = (
            (self.settings.llm_judge_model or self.settings.llm_model)
            if has_dedicated_judge
            else None
        )

        llm_verdicts: dict[int, SentenceVerdict] = {}
        if use_llm_judge:
            try:
                sys_prompt, _ = load_prompt("verify_citations", "v1")
            except FileNotFoundError:
                sys_prompt = ""
            for start in range(0, len(cited_batch), 10) if sys_prompt else []:
                chunk_batch = cited_batch[start : start + 10]
                payload_lines = []
                for s in chunk_batch:
                    ev_texts = [
                        f"[{eid}] {ev_map[eid].chunk.text[:600]}"
                        for eid in effective_cits_map[s.idx]
                        if eid in ev_map
                    ]
                    payload_lines.append(
                        f"Sentence {s.idx}: {s.text}\nCited Evidences:\n" + "\n".join(ev_texts)
                    )
                user_prompt = "\n\n---\n\n".join(payload_lines)
                for _attempt in range(2):
                    try:
                        raw, _ = judge_client.chat_completion(
                            [
                                {"role": "system", "content": sys_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            model=judge_model,
                            base_url=judge_url,
                            api_key=judge_key,
                            temperature=0.0,
                            max_tokens=1200,
                        )
                        match = re.search(r"\[.*\]", raw, re.S)
                        parsed = json.loads(match.group(0) if match else raw)
                        for item in parsed:
                            s_idx = int(item["sentence_idx"])
                            label = str(item.get("label", "unverified"))
                            if label not in {"supported", "partial", "unsupported"}:
                                label = "unverified"
                            raw_conf = item.get("confidence")
                            conf = (
                                max(0.0, min(1.0, float(raw_conf)))
                                if isinstance(raw_conf, (int, float))
                                else _DEFAULT_LLM_CONFIDENCE.get(label, 0.5)
                            )
                            llm_verdicts[s_idx] = SentenceVerdict(
                                sentence_idx=s_idx,
                                label=label,  # type: ignore[arg-type]
                                quotes=list(item.get("quotes") or []),
                                reason=item.get("reason"),
                                confidence=round(conf, 3),
                                verification_method="llm_judge",
                            )
                        break
                    except Exception:
                        continue

        for s in cited_batch:
            if s.idx in llm_verdicts:
                verdicts.append(llm_verdicts[s.idx])
                continue
            # Offline lexical entailment fallback with calibrated confidence
            eff_cits = effective_cits_map[s.idx]
            s_toks = set(tokenize_multilingual(s.text))
            combined_ev_text = " ".join(
                ev_map[eid].chunk.text for eid in eff_cits if eid in ev_map
            )
            e_toks = set(tokenize_multilingual(combined_ev_text))
            overlap_ratio = len(s_toks & e_toks) / max(1, len(s_toks))
            first_eid = eff_cits[0]
            quote = (
                _best_matching_quote(s.text, ev_map[first_eid].chunk.text)
                if first_eid in ev_map
                else ""
            )
            if overlap_ratio >= 0.25:
                label = "supported"
                reason = None
                confidence = min(0.95, round(0.65 + overlap_ratio * 0.45, 3))
            elif overlap_ratio >= 0.10:
                label = "partial"
                reason = "仅部分内容与所引原文直接重合"
                confidence = round(0.35 + overlap_ratio * 1.2, 3)
            else:
                label = "unsupported"
                reason = "所引原文未直接支持该句陈述"
                confidence = round(max(0.05, overlap_ratio * 2.0), 3)
            verdicts.append(
                SentenceVerdict(
                    sentence_idx=s.idx,
                    label=label,  # type: ignore[arg-type]
                    quotes=[{"evidence": first_eid, "quote": quote}] if quote else [],
                    reason=reason,
                    confidence=confidence,
                    verification_method="lexical_entailment",
                )
            )

        verdicts.sort(key=lambda v: v.sentence_idx)
        return verdicts


def apply_strict_mode(
    sentences: list[AnswerSentence],
    verdicts: list[SentenceVerdict],
) -> tuple[str, int]:
    """Remove `unsupported` and `uncited` sentences when strict=True (specs/05 §2.2)."""
    verdict_map = {v.sentence_idx: v for v in verdicts}
    kept: list[str] = []
    removed = 0
    for s in sentences:
        v = verdict_map.get(s.idx)
        if v and v.label in ("unsupported", "uncited"):
            removed += 1
            continue
        kept.append(s.text)

    if not kept:
        return "", removed
    text = " ".join(kept)
    if removed > 0:
        text += f"\n\n（严格模式：已移除 {removed} 处无法核实的陈述）"
    return text, removed
