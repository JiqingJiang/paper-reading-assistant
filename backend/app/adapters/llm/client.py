"""LiteLLM-powered multi-provider LLM adapter with streaming, thinking depth, and offline fallback."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any, Literal

from app.config import Settings

ThinkingDepth = Literal["off", "low", "medium", "high"]

_KNOWN_LITELLM_PREFIXES = (
    "openai/",
    "anthropic/",
    "gemini/",
    "deepseek/",
    "openrouter/",
    "ollama/",
    "azure/",
    "bedrock/",
    "vertex_ai/",
)

_DEFAULT_NATIVE_URLS = {
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "openrouter": "https://openrouter.ai/api/v1",
}


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        *,
        provider_type: str = "openai_compatible",
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        disable_thinking: bool | None = None,
        allow_empty_key: bool = False,
    ) -> None:
        self.settings = settings
        self.provider_type = provider_type or "openai_compatible"
        self._base_url = base_url
        self._api_key = api_key
        self._model = model
        self._disable_thinking = disable_thinking
        self._allow_empty_key = allow_empty_key

    @property
    def active_base_url(self) -> str:
        return (self._base_url if self._base_url is not None else self.settings.llm_base_url).rstrip(
            "/"
        )

    @property
    def active_api_key(self) -> str:
        return self._api_key if self._api_key is not None else self.settings.llm_api_key

    @property
    def active_model(self) -> str:
        return self._model if self._model is not None else self.settings.llm_model

    @property
    def is_configured(self) -> bool:
        return bool(self.active_api_key.strip()) or (
            self._allow_empty_key and bool(self.active_base_url)
        )

    def _should_disable_thinking(self, used_url: str) -> bool:
        if self._disable_thinking is not None:
            return self._disable_thinking
        return "bigmodel.cn" in used_url

    def _format_litellm_model(self, raw_model: str, used_url: str) -> tuple[str, str | None]:
        """Return (litellm_model_id, optional_api_base) for the configured provider."""
        model = raw_model.strip()
        ptype = self.provider_type.lower()

        if model.startswith(_KNOWN_LITELLM_PREFIXES):
            native_default = _DEFAULT_NATIVE_URLS.get(ptype)
            api_base = used_url if (used_url and used_url != native_default) else None
            return model, api_base

        if ptype == "anthropic":
            api_base = (
                used_url
                if used_url and used_url != _DEFAULT_NATIVE_URLS["anthropic"]
                else None
            )
            return f"anthropic/{model}", api_base

        if ptype == "gemini":
            api_base = (
                used_url if used_url and used_url != _DEFAULT_NATIVE_URLS["gemini"] else None
            )
            return f"gemini/{model}", api_base

        if ptype == "openrouter":
            api_base = (
                used_url
                if used_url and used_url != _DEFAULT_NATIVE_URLS["openrouter"]
                else None
            )
            return f"openrouter/{model}", api_base

        # OpenAI, DeepSeek, Zhipu, DashScope, Moonshot, Ollama (/v1), custom OpenAI-compatible
        return f"openai/{model}", (used_url or None)

    def build_litellm_kwargs(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        stream: bool = False,
        thinking_depth: ThinkingDepth | None = None,
    ) -> dict[str, Any]:
        used_key = (api_key if api_key is not None else self.active_api_key).strip()
        used_url = (base_url or self.active_base_url).rstrip("/")
        raw_model = (model or self.active_model).strip()
        litellm_model, api_base = self._format_litellm_model(raw_model, used_url)

        effective_depth: ThinkingDepth | None = thinking_depth
        if effective_depth is None and self._should_disable_thinking(used_url):
            effective_depth = "off"

        effective_max_tokens = max_tokens
        if effective_depth == "medium":
            effective_max_tokens = max(max_tokens, 6144)
        elif effective_depth == "high":
            effective_max_tokens = max(max_tokens, 8192)

        kwargs: dict[str, Any] = {
            "model": litellm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
            "stream": stream,
            "drop_params": True,
            "timeout": 90.0 if stream else 60.0,
        }
        if api_base:
            kwargs["api_base"] = api_base
        if used_key:
            kwargs["api_key"] = used_key
        elif self._allow_empty_key:
            kwargs["api_key"] = "ollama"

        # Map unified thinking_depth across providers via LiteLLM
        is_zhipu = self.provider_type == "zhipu" or "bigmodel.cn" in used_url
        if is_zhipu:
            if effective_depth == "off":
                kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
            elif effective_depth in ("low", "medium", "high"):
                kwargs["extra_body"] = {"thinking": {"type": "enabled"}}
                kwargs["reasoning_effort"] = effective_depth
        elif effective_depth in ("low", "medium", "high"):
            kwargs["reasoning_effort"] = effective_depth
        elif effective_depth == "off":
            if self.provider_type == "anthropic" or "claude" in raw_model.lower():
                kwargs["thinking"] = {"type": "disabled"}
            elif self.provider_type == "gemini" or "gemini" in raw_model.lower():
                kwargs["reasoning_effort"] = "disable"

        return kwargs

    @staticmethod
    def _import_litellm() -> Any:
        import litellm

        litellm.drop_params = True
        litellm.suppress_debug_info = True
        return litellm

    def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        thinking_depth: ThinkingDepth | None = None,
    ) -> tuple[str, dict[str, int]]:
        used_key = (api_key if api_key is not None else self.active_api_key).strip()
        used_url = (base_url or self.active_base_url).rstrip("/")

        if used_key or (self._allow_empty_key and used_url):
            litellm = self._import_litellm()
            kwargs = self.build_litellm_kwargs(
                messages,
                model=model,
                base_url=base_url,
                api_key=api_key,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=False,
                thinking_depth=thinking_depth,
            )
            resp = litellm.completion(**kwargs)
            choice = resp.choices[0]
            msg = choice.message
            text = (getattr(msg, "content", None) or "") if msg is not None else ""
            usage = getattr(resp, "usage", None)
            prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
            completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
            return text, {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            }

        # Offline grounded fallback: synthesize concise answer strictly from <EVIDENCE> blocks
        text = self._offline_grounded_synthesis(messages)
        return text, {"prompt_tokens": 0, "completion_tokens": len(text) // 2}

    @staticmethod
    def _extract_stream_deltas(chunk: Any) -> tuple[str, str]:
        """Extract (thinking_delta, content_delta) from a LiteLLM streaming chunk."""
        choices = getattr(chunk, "choices", None)
        if not choices and isinstance(chunk, dict):
            choices = chunk.get("choices")
        if not choices:
            return "", ""

        first = choices[0]
        delta = getattr(first, "delta", None)
        if delta is None and isinstance(first, dict):
            delta = first.get("delta")
        if delta is None:
            return "", ""

        def _get(obj: Any, key: str) -> Any:
            if isinstance(obj, dict):
                return obj.get(key)
            val = getattr(obj, key, None)
            if val is None:
                extra = getattr(obj, "model_extra", None)
                if isinstance(extra, dict):
                    val = extra.get(key)
            return val

        content = _get(delta, "content")
        reasoning = _get(delta, "reasoning_content")
        if not reasoning:
            blocks = _get(delta, "thinking_blocks")
            if isinstance(blocks, list):
                parts = [
                    str(b.get("thinking", ""))
                    for b in blocks
                    if isinstance(b, dict) and b.get("thinking")
                ]
                reasoning = "".join(parts)

        return (str(reasoning) if reasoning else ""), (str(content) if content else "")

    def stream_chat_events(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        thinking_depth: ThinkingDepth | None = None,
    ) -> Iterator[tuple[Literal["thinking", "token"], str]]:
        if self.is_configured:
            litellm = self._import_litellm()
            kwargs = self.build_litellm_kwargs(
                messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
                thinking_depth=thinking_depth,
            )
            response = litellm.completion(**kwargs)
            for chunk in response:
                thinking_delta, content_delta = self._extract_stream_deltas(chunk)
                if thinking_delta:
                    yield ("thinking", thinking_delta)
                if content_delta:
                    yield ("token", content_delta)
            return

        # Offline streaming fallback
        full_text = self._offline_grounded_synthesis(messages)
        step = 18
        for i in range(0, len(full_text), step):
            yield ("token", full_text[i : i + step])

    def stream_chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        thinking_depth: ThinkingDepth | None = None,
    ) -> Iterator[str]:
        for kind, text in self.stream_chat_events(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            thinking_depth=thinking_depth,
        ):
            if kind == "token":
                yield text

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


__all__ = ["LLMClient", "ThinkingDepth"]
