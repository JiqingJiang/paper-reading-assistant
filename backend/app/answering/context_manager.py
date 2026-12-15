"""Multi-turn conversation context compression, token budgeting, and coreference resolution."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from app.adapters.llm.client import LLMClient
from app.db.models import ChatMessageORM, ChatSessionORM
from app.indexing.tokenizer import count_tokens

_COREF_RE = re.compile(
    r"(它|他|她|它们|这个|那个|这些|那些|这种|那种|该方法|这方法|该论文|这篇|那篇|"
    r"第一篇|第二篇|第三篇|第四篇|第五篇|上述|上面|前面|刚才|前者|后者|"
    r"继续|展开|具体说说|详细说说|再说说|进一步|为什么|怎么做|怎么改进|还有吗|用中文|翻译|"
    r"\b(?:it|its|this|that|they|their|them|these|those|above|previous|former|latter|elaborate)\b)",
    re.IGNORECASE,
)


def compact_message_for_history(content: str, max_tokens: int = 450) -> str:
    """Trim an overly long historical message while preserving Markdown headings and key lead/tail."""
    text = content.strip()
    if not text or count_tokens(text) <= max_tokens:
        return text

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    headings = [ln for ln in lines if ln.startswith("#")]

    # Put heading outline first so it is never truncated away under tight token budgets
    parts: list[str] = []
    if headings:
        outline = " / ".join(h.lstrip("# ").strip() for h in headings[:8])
        parts.append(f"[要点目录：{outline}]")

    char_budget = max(180, max_tokens * 2)
    used_chars = sum(len(p) for p in parts) + 16
    remaining = max(120, char_budget - used_chars)
    lead_cap = int(remaining * 0.72)
    tail_cap = remaining - lead_cap

    lead = text[:lead_cap].rstrip()
    parts.append(lead)
    if len(text) > lead_cap + 60 and tail_cap >= 40:
        tail = text[-tail_cap:].lstrip()
        if tail and tail not in lead:
            parts.append(f"…{tail}")

    return "\n".join(parts)


def needs_query_rewrite(query: str, has_history: bool) -> bool:
    """Gate LLM query rewrite to follow-ups containing pronouns, references, or short ellipsis."""
    if not has_history:
        return False
    q = query.strip()
    if not q:
        return False
    if len(q) < 36:
        return True
    return bool(_COREF_RE.search(q))


def rewrite_followup_query(
    query: str,
    recent_history: list[dict[str, str]],
    rolling_summary: str,
    llm: LLMClient,
) -> str:
    """Resolve coreferences (e.g. '它', '第一篇', '这个方法') into a standalone search query."""
    cleaned = query.strip()
    if not cleaned:
        return cleaned

    if not llm.is_configured:
        # Offline deterministic fallback: if very short follow-up, anchor with last user turn
        if len(cleaned) < 20:
            last_user = next(
                (m["content"] for m in reversed(recent_history) if m.get("role") == "user"),
                "",
            )
            if last_user and last_user != cleaned:
                return f"{last_user[:80]} {cleaned}".strip()
        return cleaned

    context_blocks: list[str] = []
    if rolling_summary.strip():
        context_blocks.append(f"[早期对话摘要]\n{rolling_summary.strip()}")
    if recent_history:
        hist_lines = [
            f"{m['role']}: {compact_message_for_history(m['content'], max_tokens=260)}"
            for m in recent_history[-4:]
        ]
        context_blocks.append("[近期对话]\n" + "\n".join(hist_lines))

    prompt = (
        "\n\n".join(context_blocks)
        + f"\n\n[当前追问]\n{cleaned}\n\n"
        + "请将「当前追问」改写为一个不依赖上下文就能看懂的独立学术检索问题。"
    )
    try:
        rewritten, _ = llm.chat_completion(
            [
                {
                    "role": "system",
                    "content": (
                        "你是学术检索查询改写助手。请结合对话摘要与近期对话，将用户的多轮追问（如「它」「这个方法」「第一篇论文」「展开说说」等指代）"
                        "还原为包含具体论文名、算法名或概念名的独立、简洁检索问题。只输出改写后的问题本身，不要解释。"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=180,
            temperature=0.0,
        )
        candidate = rewritten.strip().strip('"').strip("'")
        if candidate and len(candidate) <= 400:
            return candidate
    except Exception:
        pass
    return cleaned


def _summarize_overflow_messages(
    existing_summary: str,
    overflow_msgs: list[ChatMessageORM],
    llm: LLMClient,
) -> str:
    """Incrementally compress overflowed turns into a concise structured memory summary."""
    turn_lines = [
        f"{'用户' if m.role == 'user' else '助手'}: {compact_message_for_history(m.content, max_tokens=220)}"
        for m in overflow_msgs
        if m.content.strip()
    ]
    if not turn_lines:
        return existing_summary

    if llm.is_configured:
        user_content = ""
        if existing_summary.strip():
            user_content += f"[已有早期摘要]\n{existing_summary.strip()}\n\n"
        user_content += "[新增需压缩的对话]\n" + "\n".join(turn_lines)
        try:
            summary, _ = llm.chat_completion(
                [
                    {
                        "role": "system",
                        "content": (
                            "请将学术论文问答的早期对话增量压缩为不超过 350 字的中文结构化摘要。"
                            "必须保留：1) 讨论过的论文/算法/核心概念实体名；2) 已得出的关键结论或数据；"
                            "3) 用户明确提出的持久要求（如语言、关注视角）。删除寒暄与重复细节。"
                        ),
                    },
                    {"role": "user", "content": user_content},
                ],
                max_tokens=450,
                temperature=0.1,
            )
            if summary.strip():
                return summary.strip()[:800]
        except Exception:
            pass

    # Deterministic offline fallback summary
    snippets: list[str] = []
    if existing_summary.strip():
        snippets.append(existing_summary.strip())
    for m in overflow_msgs:
        txt = m.content.strip().replace("\n", " ")
        if not txt:
            continue
        prefix = "问" if m.role == "user" else "答"
        snippets.append(f"{prefix}: {txt[:90]}")
    combined = "；".join(snippets)
    return combined[-600:] if len(combined) > 600 else combined


def _extract_json_object(raw: str) -> dict[str, object] | None:
    text = raw.strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    else:
        brace = re.search(r"\{.*\}", text, re.S)
        if brace:
            text = brace.group(0)
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _merge_pinned_notes(
    existing: list[str],
    candidates: list[str],
    dismissed: set[str],
    max_items: int = 8,
) -> list[str]:
    merged: list[str] = []
    seen_norm: set[str] = set()

    def _norm(s: str) -> str:
        return re.sub(r"[\s，。；：、,.!?;:]+", "", s).lower()

    dismissed_norm = {_norm(x) for x in dismissed if x.strip()}
    for item in existing:
        cleaned = item.strip()
        if not cleaned:
            continue
        key = _norm(cleaned)
        if key and key not in seen_norm:
            seen_norm.add(key)
            merged.append(cleaned)

    for item in candidates:
        cleaned = str(item).strip().lstrip("-•* ").strip()
        if not cleaned or len(cleaned) < 4:
            continue
        cleaned = cleaned[:140]
        key = _norm(cleaned)
        if not key or key in seen_norm or key in dismissed_norm:
            continue
        seen_norm.add(key)
        merged.append(cleaned)
        if len(merged) >= max_items:
            break

    return merged[:max_items]


def update_session_memory_from_messages(
    sess: ChatSessionORM,
    all_msgs: list[ChatMessageORM],
    llm: LLMClient,
    *,
    force: bool = False,
) -> bool:
    """Automatically extract rolling summary & persistent key constraints/conclusions into session settings.

    Users can inspect, edit, or remove any generated item in the Session Memory modal.
    """
    valid_msgs = [m for m in all_msgs if m.content.strip() and m.status != "error"]
    if not valid_msgs:
        return False

    settings_dict = dict(sess.settings or {})
    last_msg_id = valid_msgs[-1].id
    if not force and settings_dict.get("memory_last_msg_id") == last_msg_id:
        return False

    existing_summary = str(settings_dict.get("rolling_summary") or "").strip()
    existing_pins = [
        str(x).strip() for x in (settings_dict.get("pinned_notes") or []) if str(x).strip()
    ]
    dismissed_pins = {
        str(x).strip() for x in (settings_dict.get("dismissed_pins") or []) if str(x).strip()
    }

    recent_window = valid_msgs[-8:]
    turn_lines = [
        f"{'用户' if m.role == 'user' else '助手'}: {compact_message_for_history(m.content, max_tokens=260)}"
        for m in recent_window
    ]

    next_summary = existing_summary
    new_pin_candidates: list[str] = []

    if llm.is_configured:
        prompt_parts: list[str] = []
        if existing_summary:
            prompt_parts.append(f"[当前会话摘要]\n{existing_summary}")
        if existing_pins:
            prompt_parts.append("[当前已钉选要点]\n" + "\n".join(f"- {p}" for p in existing_pins))
        prompt_parts.append("[近期对话记录]\n" + "\n".join(turn_lines))

        try:
            raw, _ = llm.chat_completion(
                [
                    {
                        "role": "system",
                        "content": (
                            "你是科研论文会话记忆提炼助手。请根据对话内容，自动维护两项防遗忘记忆，并严格输出 JSON：\n"
                            "{\n"
                            '  "rolling_summary": "不超过 320 字的中文结构化研究摘要，记录已讨论的论文/方法/实验指标与当前进展",\n'
                            '  "pinned_notes": ["1 到 4 条最关键的持久约束、研究视角或已验证核心结论，每条不超过 50 字"]\n'
                            "}\n"
                            "要求：只提炼真实出现在对话中的实体、约束和结论，不要编造，不要输出 JSON 以外的解释。"
                        ),
                    },
                    {"role": "user", "content": "\n\n".join(prompt_parts)},
                ],
                max_tokens=900,
                temperature=0.1,
            )
            parsed = _extract_json_object(raw)
            if parsed:
                cand_summary = str(parsed.get("rolling_summary") or "").strip()
                if cand_summary:
                    next_summary = cand_summary[:800]
                cand_pins = parsed.get("pinned_notes")
                if isinstance(cand_pins, list):
                    new_pin_candidates = [str(x).strip() for x in cand_pins if str(x).strip()]
        except Exception:
            pass

    # Deterministic fallback when offline or LLM returned unparseable output
    if not next_summary:
        user_qs = [
            m.content.strip().replace("\n", " ")[:80] for m in recent_window if m.role == "user"
        ]
        asst_ans = [
            re.sub(r"\s+", " ", m.content.strip())[:110]
            for m in recent_window
            if m.role == "assistant"
        ]
        parts: list[str] = []
        if user_qs:
            parts.append("关注问题：" + "；".join(user_qs[-3:]))
        if asst_ans:
            parts.append("阶段结论：" + asst_ans[-1])
        next_summary = "\n".join(parts)[:600]

    if not new_pin_candidates:
        # Extract concise user focus/constraint from the latest user turn as a helpful starter pin
        last_user = next(
            (m.content.strip() for m in reversed(recent_window) if m.role == "user"), ""
        )
        if last_user:
            clean_q = re.sub(r"\s+", " ", last_user)[:60]
            new_pin_candidates.append(f"当前研究焦点：{clean_q}")

    merged_pins = _merge_pinned_notes(
        existing_pins, new_pin_candidates, dismissed_pins, max_items=8
    )

    settings_dict["rolling_summary"] = next_summary
    settings_dict["pinned_notes"] = merged_pins
    settings_dict["memory_last_msg_id"] = last_msg_id
    settings_dict["memory_auto_updated_at"] = datetime.now(UTC).isoformat()
    sess.settings = settings_dict
    return True


def prepare_session_context(
    sess: ChatSessionORM,
    prior_msgs: list[ChatMessageORM],
    llm: LLMClient,
    *,
    keep_recent: int = 6,
    history_budget_tokens: int = 2400,
) -> tuple[str, list[dict[str, str]], bool]:
    """Maintain rolling summary for early turns and enforce token budget on recent turns.

    Returns (rolling_summary, budgeted_recent_history, session_settings_mutated).
    """
    settings_dict = dict(sess.settings or {})
    rolling_summary = str(settings_dict.get("rolling_summary") or "")
    summarized_until_id = str(settings_dict.get("summarized_until_msg_id") or "")
    mutated = False

    if len(prior_msgs) > keep_recent:
        overflow_pool = prior_msgs[:-keep_recent]
        # Find only newly overflowed messages after summarized_until_id
        start_idx = 0
        if summarized_until_id:
            for idx, msg in enumerate(overflow_pool):
                if msg.id == summarized_until_id:
                    start_idx = idx + 1
                    break
        newly_overflowed = overflow_pool[start_idx:]
        if newly_overflowed:
            rolling_summary = _summarize_overflow_messages(rolling_summary, newly_overflowed, llm)
            settings_dict["rolling_summary"] = rolling_summary
            settings_dict["summarized_until_msg_id"] = newly_overflowed[-1].id
            sess.settings = settings_dict
            mutated = True

    recent_slice = prior_msgs[-keep_recent:] if keep_recent > 0 else []

    # Compact & apply token budget from newest to oldest, then restore chronological order
    selected_rev: list[dict[str, str]] = []
    used_tokens = 0
    for msg in reversed(recent_slice):
        if not msg.content.strip():
            continue
        compacted = compact_message_for_history(msg.content, max_tokens=500)
        t_cost = count_tokens(compacted)
        if selected_rev and used_tokens + t_cost > history_budget_tokens:
            break
        selected_rev.append({"role": msg.role, "content": compacted})
        used_tokens += t_cost

    selected_rev.reverse()
    return rolling_summary, selected_rev, mutated
