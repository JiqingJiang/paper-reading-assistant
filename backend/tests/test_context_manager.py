"""Unit tests for multi-turn context compression, token budgeting, and coreference resolution."""

from __future__ import annotations

from datetime import UTC, datetime

from app.adapters.llm.client import LLMClient
from app.answering.context_manager import (
    compact_message_for_history,
    needs_query_rewrite,
    prepare_session_context,
    rewrite_followup_query,
)
from app.config import Settings
from app.db.models import ChatMessageORM, ChatSessionORM


class _FakeLLM(LLMClient):
    def __init__(self, reply: str) -> None:
        super().__init__(Settings(llm_api_key="test-key"))
        self.reply = reply
        self.calls: list[list[dict[str, str]]] = []

    def chat_completion(self, messages, **kwargs):  # type: ignore[override]
        self.calls.append(messages)
        return self.reply, {"prompt_tokens": 10, "completion_tokens": 10}


def _make_msg(idx: int, role: str, content: str) -> ChatMessageORM:
    return ChatMessageORM(
        id=f"msg-{idx}",
        session_id="sess-1",
        role=role,
        content=content,
        created_at=datetime.now(UTC),
    )


def test_needs_query_rewrite_gating() -> None:
    assert needs_query_rewrite("它的收敛速度如何？", has_history=False) is False
    assert needs_query_rewrite("它的收敛速度如何？", has_history=True) is True
    assert needs_query_rewrite("第一篇论文的实验数据集是什么？", has_history=True) is True
    assert needs_query_rewrite("展开说说", has_history=True) is True
    long_standalone = "请详细分析 FlashAttention 论文中分块注意力算法在长序列 Transformer 训练中的显存复杂度与吞吐优化分析"
    assert needs_query_rewrite(long_standalone, has_history=True) is False


def test_compact_message_preserves_headings_and_caps_length() -> None:
    long_reply = (
        "### 1. 真问题\n"
        + ("标准注意力机制在长序列场景下显存占用呈二次增长。" * 40)
        + "\n### 2. 核心方法\n"
        + ("提出分块在线 Softmax 策略以减少显存读写开销。" * 40)
        + "\n### 3. 局限\n在极短序列场景下硬件并行收益相对有限。"
    )
    compacted = compact_message_for_history(long_reply, max_tokens=200)
    assert len(compacted) < len(long_reply)
    assert "要点目录" in compacted
    assert "1. 真问题" in compacted
    assert "2. 核心方法" in compacted


def test_prepare_session_context_rolls_summary_incrementally() -> None:
    sess = ChatSessionORM(
        id="sess-1",
        user_id="u-1",
        title="多轮测试",
        scope_type="paper",
        scope_ids=["p-1"],
        settings={},
    )
    msgs = [
        _make_msg(
            i, "user" if i % 2 == 0 else "assistant", f"第 {i} 条关于 FlashAttention 的讨论内容。"
        )
        for i in range(10)
    ]
    fake_llm = _FakeLLM("摘要：双方讨论了 FlashAttention 的分块注意力方法与显存优化。")

    summary, recent, mutated = prepare_session_context(sess, msgs, fake_llm, keep_recent=6)
    assert mutated is True
    assert "FlashAttention" in summary
    assert len(recent) == 6
    assert sess.settings["summarized_until_msg_id"] == "msg-3"
    assert len(fake_llm.calls) == 1

    # Calling again with same messages should NOT re-invoke LLM summarization
    summary2, recent2, mutated2 = prepare_session_context(sess, msgs, fake_llm, keep_recent=6)
    assert mutated2 is False
    assert summary2 == summary
    assert len(recent2) == 6
    assert len(fake_llm.calls) == 1


def test_rewrite_followup_query_uses_summary_and_recent_history() -> None:
    fake_llm = _FakeLLM("FlashAttention 的分块注意力方法如何降低长序列显存占用？")
    rewritten = rewrite_followup_query(
        "它怎么降低显存占用的？",
        recent_history=[
            {"role": "user", "content": "这篇论文核心方法是什么？"},
            {
                "role": "assistant",
                "content": "### 核心方法\n提出了 FlashAttention 分块注意力方法。",
            },
        ],
        rolling_summary="已讨论长序列 Transformer 显存瓶颈问题。",
        llm=fake_llm,
    )
    assert "FlashAttention" in rewritten
    assert len(fake_llm.calls) == 1
    sent_prompt = fake_llm.calls[0][1]["content"]
    assert "已讨论长序列 Transformer 显存瓶颈问题" in sent_prompt
    assert "分块注意力" in sent_prompt
