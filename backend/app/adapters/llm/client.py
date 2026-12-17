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

# Models whose reasoning/thinking mode is mandatory and cannot be disabled.
_ALWAYS_THINKING_RE = re.compile(
    r"(?:^|/)(?:"
    r"deepseek-reasoner|"
    r"deepseek-r1(?:[-_.]|$)|"
    r"qwq(?:[-_.]|$)|"
    r"glm-z1(?:[-_.]|$)|"
    r"o1(?:[-_.]|$)|"
    r"o3(?:[-_.]|$)|"
    r"o4(?:[-_.]|$)|"
    r"gemini-2\.5-pro(?:[-_.]|$)|"
    r"gemini-3(?:\.\d+)?-pro(?:[-_.]|$)|"
    r".*[-_](?:thinking|reasoner|r1)(?:[-_.]|$)"
    r")",
    re.IGNORECASE,
)

_DISABLE_THINKING_ERR_RE = re.compile(
    r"(thinking|reasoning|reasoning_effort|enable_thinking|cannot be disabled|not supported|unsupported|invalid parameter|思考|推理|不支持关闭|始终思考|强制思考)",
    re.IGNORECASE,
)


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
        return (
            self._base_url if self._base_url is not None else self.settings.llm_base_url
        ).rstrip("/")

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

    @staticmethod
    def is_always_thinking_model(raw_model: str) -> bool:
        """Return True if the model has mandatory thinking mode that cannot be turned off."""
        cleaned = raw_model.strip()
        if not cleaned:
            return False
        return bool(_ALWAYS_THINKING_RE.search(cleaned))

    def _should_disable_thinking(self, used_url: str, raw_model: str = "") -> bool:
        if raw_model and self.is_always_thinking_model(raw_model):
            return False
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
                used_url if used_url and used_url != _DEFAULT_NATIVE_URLS["anthropic"] else None
            )
            return f"anthropic/{model}", api_base

        if ptype == "gemini":
            api_base = used_url if used_url and used_url != _DEFAULT_NATIVE_URLS["gemini"] else None
            return f"gemini/{model}", api_base

        if ptype == "openrouter":
            api_base = (
                used_url if used_url and used_url != _DEFAULT_NATIVE_URLS["openrouter"] else None
            )
            return f"openrouter/{model}", api_base

        # OpenAI, DeepSeek, Zhipu, DashScope, Moonshot, Ollama (/v1), custom OpenAI-compatible
        return f"openai/{model}", (used_url or None)

    @staticmethod
    def _has_disable_thinking_params(kwargs: dict[str, Any]) -> bool:
        extra = kwargs.get("extra_body")
        if isinstance(extra, dict):
            th = extra.get("thinking")
            if isinstance(th, dict) and th.get("type") == "disabled":
                return True
        if (
            isinstance(kwargs.get("thinking"), dict)
            and kwargs["thinking"].get("type") == "disabled"
        ):
            return True
        return kwargs.get("reasoning_effort") in ("disable", "none")

    @staticmethod
    def _strip_disable_thinking_params(kwargs: dict[str, Any], *, stream: bool) -> dict[str, Any]:
        """Remove disable-thinking flags and raise max_tokens so mandatory-thinking models succeed."""
        cleaned = dict(kwargs)
        extra = cleaned.get("extra_body")
        if isinstance(extra, dict):
            new_extra = {k: v for k, v in extra.items() if k != "thinking"}
            if new_extra:
                cleaned["extra_body"] = new_extra
            else:
                cleaned.pop("extra_body", None)
        if (
            isinstance(cleaned.get("thinking"), dict)
            and cleaned["thinking"].get("type") == "disabled"
        ):
            cleaned.pop("thinking", None)
        if cleaned.get("reasoning_effort") in ("disable", "none"):
            cleaned.pop("reasoning_effort", None)

        min_budget = 12288 if stream else 4096
        cleaned["max_tokens"] = max(int(cleaned.get("max_tokens") or 0), min_budget)
        cleaned["timeout"] = max(float(cleaned.get("timeout") or 60.0), 120.0 if stream else 90.0)
        return cleaned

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

        always_thinking = self.is_always_thinking_model(raw_model)

        effective_depth: ThinkingDepth | None = thinking_depth
        if effective_depth is None and self._should_disable_thinking(used_url, raw_model):
            effective_depth = "off"
        if always_thinking and effective_depth == "off":
            # Mandatory-thinking models cannot disable thinking; use low budget instead of sending invalid disable flags.
            effective_depth = "low"

        # Ensure generous completion token budgets whenever thinking is active so reasoning never starves final output.
        effective_max_tokens = max_tokens
        if always_thinking:
            if stream:
                budget_map = {"low": 12288, "medium": 16384, "high": 24576}
                effective_max_tokens = max(
                    max_tokens, budget_map.get(effective_depth or "low", 12288)
                )
            else:
                effective_max_tokens = max(max_tokens, 4096)
        elif effective_depth == "low":
            effective_max_tokens = max(max_tokens, 6144 if stream else 4096)
        elif effective_depth == "medium":
            effective_max_tokens = max(max_tokens, 10240 if stream else 6144)
        elif effective_depth == "high":
            effective_max_tokens = max(max_tokens, 16384 if stream else 8192)

        thinking_active = always_thinking or effective_depth in ("low", "medium", "high")
        timeout_sec = (
            (150.0 if thinking_active else 90.0) if stream else (90.0 if thinking_active else 60.0)
        )

        kwargs: dict[str, Any] = {
            "model": litellm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
            "stream": stream,
            "drop_params": True,
            "timeout": timeout_sec,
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
            if effective_depth == "off" and not always_thinking:
                kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
            elif effective_depth in ("low", "medium", "high"):
                kwargs["extra_body"] = {"thinking": {"type": "enabled"}}
                if not always_thinking:
                    kwargs["reasoning_effort"] = effective_depth
        elif effective_depth in ("low", "medium", "high"):
            if not always_thinking or re.search(r"(?:^|/)(?:o1|o3|o4|gemini-)", raw_model, re.I):
                kwargs["reasoning_effort"] = effective_depth
        elif effective_depth == "off" and not always_thinking:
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

    def _call_completion_with_fallback(
        self, litellm: Any, kwargs: dict[str, Any], *, stream: bool
    ) -> tuple[Any, dict[str, Any]]:
        """Invoke litellm.completion and auto-retry if thinking/reasoning params are rejected."""
        try:
            return litellm.completion(**kwargs), kwargs
        except Exception as exc:
            err_text = str(exc)
            if self._has_disable_thinking_params(kwargs) and _DISABLE_THINKING_ERR_RE.search(
                err_text
            ):
                retry_kwargs = self._strip_disable_thinking_params(kwargs, stream=stream)
                try:
                    return litellm.completion(**retry_kwargs), retry_kwargs
                except Exception:
                    retry_low = dict(retry_kwargs)
                    retry_low["reasoning_effort"] = "low"
                    return litellm.completion(**retry_low), retry_low
            if kwargs.get("reasoning_effort") == "medium" and _DISABLE_THINKING_ERR_RE.search(
                err_text
            ):
                retry_high = dict(kwargs)
                retry_high["reasoning_effort"] = "high"
                return litellm.completion(**retry_high), retry_high
            raise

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
            resp, used_kwargs = self._call_completion_with_fallback(litellm, kwargs, stream=False)
            choice = resp.choices[0]
            msg = choice.message
            text = (getattr(msg, "content", None) or "") if msg is not None else ""
            finish_reason = getattr(choice, "finish_reason", None)

            # If a thinking model exhausted max_tokens during reasoning and returned empty content, retry once with larger budget.
            if not text.strip() and finish_reason == "length":
                retry_kwargs = dict(used_kwargs)
                retry_kwargs["max_tokens"] = max(
                    int(used_kwargs.get("max_tokens") or 4096) * 2, 8192
                )
                resp = litellm.completion(**retry_kwargs)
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
    def _extract_stream_deltas(chunk: Any) -> tuple[str, str, str | None]:
        """Extract (thinking_delta, content_delta, finish_reason) from a LiteLLM streaming chunk."""
        choices = getattr(chunk, "choices", None)
        if not choices and isinstance(chunk, dict):
            choices = chunk.get("choices")
        if not choices:
            return "", "", None

        first = choices[0]
        finish_reason = (
            first.get("finish_reason")
            if isinstance(first, dict)
            else getattr(first, "finish_reason", None)
        )
        delta = getattr(first, "delta", None)
        if delta is None and isinstance(first, dict):
            delta = first.get("delta")
        if delta is None:
            return "", "", str(finish_reason) if finish_reason else None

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
        reasoning = _get(delta, "reasoning_content") or _get(delta, "reasoning")
        if not reasoning:
            blocks = _get(delta, "thinking_blocks")
            if isinstance(blocks, list):
                parts = [
                    str(b.get("thinking", ""))
                    for b in blocks
                    if isinstance(b, dict) and b.get("thinking")
                ]
                reasoning = "".join(parts)

        return (
            (str(reasoning) if reasoning else ""),
            (str(content) if content else ""),
            str(finish_reason) if finish_reason else None,
        )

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
            response, used_kwargs = self._call_completion_with_fallback(
                litellm, kwargs, stream=True
            )
            emitted_thinking = False
            emitted_content = False
            last_finish_reason: str | None = None
            for chunk in response:
                thinking_delta, content_delta, finish_reason = self._extract_stream_deltas(chunk)
                if finish_reason:
                    last_finish_reason = finish_reason
                if thinking_delta:
                    emitted_thinking = True
                    yield ("thinking", thinking_delta)
                if content_delta:
                    emitted_content = True
                    yield ("token", content_delta)

            # Recovery: if thinking consumed the entire max_tokens budget before emitting any visible reply,
            # automatically retry once with a larger completion budget and concise-thinking guidance.
            if not emitted_content and (emitted_thinking or last_finish_reason == "length"):
                recovery_messages = list(messages) + [
                    {
                        "role": "system",
                        "content": "请精简内部推理过程，务必直接输出清晰、完整的最终中文回答并标注引用 [n]。",
                    }
                ]
                retry_kwargs = dict(used_kwargs)
                retry_kwargs["messages"] = recovery_messages
                retry_kwargs["max_tokens"] = max(
                    int(used_kwargs.get("max_tokens") or 8192) * 2, 16384
                )
                retry_response = litellm.completion(**retry_kwargs)
                for chunk in retry_response:
                    thinking_delta, content_delta, _ = self._extract_stream_deltas(chunk)
                    if thinking_delta:
                        yield ("thinking", thinking_delta)
                    if content_delta:
                        yield ("token", content_delta)
            return

        # Offline streaming fallback: only synthesize extractive snippets in automated tests;
        # in real user sessions, explicitly inform the user that no LLM API was called.
        if self.settings.app_env == "test":
            full_text = self._offline_grounded_synthesis(messages)
        else:
            full_text = (
                "⚠️ **未调用大模型 API**：当前选中的模型配置缺少有效 API Key，系统未向任何大模型发起请求（未生成真实回答）。\n\n"
                "请检查以下两项后重新提问：\n"
                "1. 点击输入框左下角的 **模型选择器**，确认已切换到你配置好 API Key 的供应商；\n"
                "2. 或前往左侧 **「设置」** 页面，添加模型供应商、填入 API Key、点击「测试连接」并设为默认。"
            )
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
