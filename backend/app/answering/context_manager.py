"""Multi-turn conversation context compression, token budgeting, and coreference resolution."""

from __future__ import annotations

import re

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
