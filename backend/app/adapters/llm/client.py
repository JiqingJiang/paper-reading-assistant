"""OpenAI-compatible LLM adapter with streaming support and offline evidence-grounded fallback."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import httpx

from app.config import Settings


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.llm_api_key.strip())

    def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> tuple[str, dict[str, int]]:
        used_key = api_key if api_key is not None else self.settings.llm_api_key
        used_url = (base_url or self.settings.llm_base_url).rstrip("/")
        used_model = model or self.settings.llm_model

        if used_key:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    f"{used_url}/chat/completions",
                    headers={"Authorization": f"Bearer {used_key}"},
                    json={
                        "model": used_model,
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                text = body["choices"][0]["message"]["content"] or ""
                usage = body.get("usage") or {}
                return text, {
                    "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                    "completion_tokens": int(usage.get("completion_tokens", 0)),
                }

        # Offline grounded fallback: synthesize concise answer strictly from <EVIDENCE> blocks
        text = self._offline_grounded_synthesis(messages)
        return text, {"prompt_tokens": 0, "completion_tokens": len(text) // 2}

    def stream_chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1500,
    ) -> Iterator[str]:
        if self.settings.llm_api_key:
            url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
            payload: dict[str, Any] = {
                "model": model or self.settings.llm_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": True,
            }
            with (
                httpx.Client(timeout=90.0) as client,
                client.stream(
                    "POST",
                    url,
                    headers={"Authorization": f"Bearer {self.settings.llm_api_key}"},
                    json=payload,
                ) as resp,
            ):
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                        delta = chunk["choices"][0].get("delta", {}).get("content")
                        if delta:
                            yield str(delta)
                    except Exception:
                        continue
            return

        # Offline streaming fallback
        full_text = self._offline_grounded_synthesis(messages)
        step = 18
        for i in range(0, len(full_text), step):
            yield full_text[i : i + step]

    @staticmethod
    def _offline_grounded_synthesis(messages: list[dict[str, str]]) -> str:
        user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        ev_matches = re.findall(
            r"\[(\d+)\]\s*[^\n]*\n(.+?)(?=\n\[\d+\]|\n</EVIDENCE>|$)", user_msg, re.S
        )
        if not ev_matches:
            return "<<NO_ANSWER>> 当前证据中未找到与该问题直接相关的内容。"

        lines: list[str] = []
        for idx_str, body in ev_matches[:2]:
            snippet = re.sub(r"\s+", " ", body.strip())
            if len(snippet) > 180:
                snippet = snippet[:180].rstrip() + "…"
            lines.append(f"根据文献原文记录：{snippet} [{idx_str}]。")
        return "\n\n".join(lines)
