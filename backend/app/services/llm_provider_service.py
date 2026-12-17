"""Multi-provider LLM configuration service with API key masking and runtime resolution."""

from __future__ import annotations

import time
from typing import cast

import httpx
from sqlalchemy import Table, select, update
from sqlalchemy.orm import Session

from app.adapters.llm.client import LLMClient
from app.adapters.security import (
    decrypt_secret,
    encrypt_secret,
    redact_secrets,
    validate_outbound_url,
)
from app.config import Settings
from app.db.base import Base, new_uuid7
from app.db.models import LLMProviderORM
from app.domain.common import AppError
from app.domain.llm_provider import (
    LLMProviderCreateRequest,
    LLMProviderDiscoverModelsRequest,
    LLMProviderDiscoverModelsResponse,
    LLMProviderPublic,
    LLMProviderTestResponse,
    LLMProviderUpdateRequest,
)

SYSTEM_ENV_PROVIDER_ID = "system:env"


def mask_api_key(raw: str) -> str:
    key = raw.strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "••••" + key[-2:] if len(key) >= 4 else "••••"
    return f"{key[:4]}••••{key[-4:]}"


def _clean_models(models: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in models:
        m = item.strip()
        if m and m not in seen:
            seen.add(m)
            cleaned.append(m)
    return cleaned


def _allows_empty_key(provider_type: str, base_url: str) -> bool:
    lower_url = base_url.lower()
    return (
        provider_type == "ollama"
        or "localhost" in lower_url
        or "127.0.0.1" in lower_url
        or "host.docker.internal" in lower_url
    )


class LLMProviderService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        # Ensure table exists for upgraded SQLite databases without manual migration
        bind = self.db.get_bind()
        if bind is not None:
            Base.metadata.create_all(bind=bind, tables=[cast(Table, LLMProviderORM.__table__)])

    def _encrypt_key(self, raw: str) -> str:
        return encrypt_secret(raw, self.settings.effective_encryption_key)

    def _decrypt_key(self, stored: str) -> str:
        return decrypt_secret(stored, self.settings.effective_encryption_key)

    def _validate_base_url(self, base_url: str) -> str:
        return validate_outbound_url(
            base_url,
            allow_private=self.settings.allow_private_outbound,
            resolve_dns=False,
        )

    def _to_public(self, row: LLMProviderORM) -> LLMProviderPublic:
        models = _clean_models(list(row.models or []))
        default_model = row.default_model or (models[0] if models else "")
        plain_key = self._decrypt_key(row.api_key or "")
        return LLMProviderPublic(
            id=row.id,
            name=row.name,
            provider_type=row.provider_type,
            base_url=row.base_url,
            has_api_key=bool(plain_key),
            api_key_masked=mask_api_key(plain_key),
            models=models,
            default_model=default_model,
            disable_thinking=bool(row.disable_thinking),
            is_default=bool(row.is_default),
            is_system_env=False,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def _build_system_env_public(self, *, is_default: bool) -> LLMProviderPublic | None:
        if not self.settings.llm_api_key.strip() and not self.settings.llm_base_url.strip():
            return None
        model_name = self.settings.llm_model.strip() or "default"
        return LLMProviderPublic(
            id=SYSTEM_ENV_PROVIDER_ID,
            name="系统默认 (.env)",
            provider_type="system_env",
            base_url=self.settings.llm_base_url.rstrip("/"),
            has_api_key=bool(self.settings.llm_api_key.strip()),
            api_key_masked=mask_api_key(self.settings.llm_api_key),
            models=[model_name],
            default_model=model_name,
            disable_thinking="bigmodel.cn" in self.settings.llm_base_url,
            is_default=is_default,
            is_system_env=True,
        )

    def list_providers(self, user_id: str) -> list[LLMProviderPublic]:
        rows = self.db.scalars(
            select(LLMProviderORM)
            .where(LLMProviderORM.user_id == user_id)
            .order_by(LLMProviderORM.is_default.desc(), LLMProviderORM.updated_at.desc())
        ).all()
        items = [self._to_public(r) for r in rows]
        has_user_default = any(item.is_default for item in items)
        has_user_configured = any(item.has_api_key for item in items)
        sys_entry = self._build_system_env_public(is_default=not has_user_default)
        if sys_entry is not None and (sys_entry.has_api_key or not has_user_configured):
            items.append(sys_entry)
        return items

    def _get_owned(self, user_id: str, provider_id: str) -> LLMProviderORM:
        if provider_id == SYSTEM_ENV_PROVIDER_ID:
            raise AppError("SYSTEM_PROVIDER_READONLY", "系统环境变量供应商不可修改或删除。", 400)
        row = self.db.scalar(
            select(LLMProviderORM).where(
                LLMProviderORM.id == provider_id,
                LLMProviderORM.user_id == user_id,
            )
        )
        if row is None:
            raise AppError("PROVIDER_NOT_FOUND", "未找到该模型供应商配置。", 404)
        return row

    def _clear_user_defaults(self, user_id: str) -> None:
        self.db.execute(
            update(LLMProviderORM)
            .where(LLMProviderORM.user_id == user_id, LLMProviderORM.is_default.is_(True))
            .values(is_default=False)
        )

    def create_provider(self, user_id: str, req: LLMProviderCreateRequest) -> LLMProviderPublic:
        models = _clean_models(req.models)
        if not models:
            raise AppError("INVALID_MODELS", "请至少配置一个模型名称。", 400)
        safe_base_url = self._validate_base_url(req.base_url)
        default_model = req.default_model.strip() or models[0]
        if default_model not in models:
            models.insert(0, default_model)

        if req.is_default:
            self._clear_user_defaults(user_id)

        row = LLMProviderORM(
            id=new_uuid7(),
            user_id=user_id,
            name=req.name.strip(),
            provider_type=req.provider_type.strip() or "openai_compatible",
            base_url=safe_base_url,
            api_key=self._encrypt_key(req.api_key),
            models=models,
            default_model=default_model,
            disable_thinking=bool(req.disable_thinking),
            is_default=bool(req.is_default),
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return self._to_public(row)

    def update_provider(
        self, user_id: str, provider_id: str, req: LLMProviderUpdateRequest
    ) -> LLMProviderPublic:
        row = self._get_owned(user_id, provider_id)

        if req.name is not None:
            row.name = req.name.strip()
        if req.provider_type is not None:
            row.provider_type = req.provider_type.strip() or "openai_compatible"
        if req.base_url is not None:
            row.base_url = self._validate_base_url(req.base_url)
        if req.api_key is not None:
            row.api_key = self._encrypt_key(req.api_key)
        if req.models is not None:
            models = _clean_models(req.models)
            if not models:
                raise AppError("INVALID_MODELS", "请至少保留一个模型名称。", 400)
            row.models = models
            if row.default_model not in models:
                row.default_model = models[0]
        if req.default_model is not None:
            dm = req.default_model.strip()
            if dm:
                row.default_model = dm
                current_models = list(row.models or [])
                if dm not in current_models:
                    row.models = [dm, *current_models]
        if req.disable_thinking is not None:
            row.disable_thinking = bool(req.disable_thinking)
        if req.is_default is not None:
            if req.is_default:
                self._clear_user_defaults(user_id)
                row.is_default = True
            else:
                row.is_default = False

        self.db.commit()
        self.db.refresh(row)
        return self._to_public(row)

    def delete_provider(self, user_id: str, provider_id: str) -> None:
        row = self._get_owned(user_id, provider_id)
        self.db.delete(row)
        self.db.commit()

    def set_default(self, user_id: str, provider_id: str) -> LLMProviderPublic:
        if provider_id == SYSTEM_ENV_PROVIDER_ID:
            self._clear_user_defaults(user_id)
            self.db.commit()
            sys_entry = self._build_system_env_public(is_default=True)
            if sys_entry is None:
                raise AppError("PROVIDER_NOT_FOUND", "系统环境变量未配置默认供应商。", 404)
            return sys_entry

        row = self._get_owned(user_id, provider_id)
        self._clear_user_defaults(user_id)
        row.is_default = True
        self.db.commit()
        self.db.refresh(row)
        return self._to_public(row)

    def resolve_runtime_llm(
        self,
        user_id: str,
        *,
        provider_id: str | None = None,
        model: str | None = None,
    ) -> tuple[LLMClient, str, str]:
        """Resolve an LLMClient instance, active model name, and human-readable provider label."""
        req_model = (model or "").strip()

        if provider_id == SYSTEM_ENV_PROVIDER_ID and self.settings.llm_api_key.strip():
            chosen_model = req_model or self.settings.llm_model
            client = LLMClient(self.settings, model=chosen_model)
            return client, chosen_model, "系统默认 (.env)"

        row: LLMProviderORM | None = None
        if provider_id and provider_id != SYSTEM_ENV_PROVIDER_ID:
            row = self._get_owned(user_id, provider_id)
        else:
            row = self.db.scalar(
                select(LLMProviderORM).where(
                    LLMProviderORM.user_id == user_id,
                    LLMProviderORM.is_default.is_(True),
                )
            )
            if row is None and not self.settings.llm_api_key.strip():
                candidates = self.db.scalars(
                    select(LLMProviderORM)
                    .where(LLMProviderORM.user_id == user_id)
                    .order_by(LLMProviderORM.updated_at.desc())
                ).all()
                row = next(
                    (c for c in candidates if self._decrypt_key(c.api_key or "").strip()), None
                )

        if row is not None:
            chosen_model = (
                req_model
                or row.default_model
                or (row.models[0] if row.models else self.settings.llm_model)
            )
            client = LLMClient(
                self.settings,
                provider_type=row.provider_type,
                base_url=row.base_url,
                api_key=self._decrypt_key(row.api_key or ""),
                model=chosen_model,
                disable_thinking=bool(row.disable_thinking),
                allow_empty_key=_allows_empty_key(row.provider_type, row.base_url),
            )
            return client, chosen_model, row.name

        chosen_model = req_model or self.settings.llm_model
        return LLMClient(self.settings, model=chosen_model), chosen_model, "系统默认 (.env)"

    def test_provider(
        self, user_id: str, provider_id: str, *, model: str | None = None
    ) -> LLMProviderTestResponse:
        client, active_model, provider_name = self.resolve_runtime_llm(
            user_id, provider_id=provider_id, model=model
        )
        if not client.is_configured:
            return LLMProviderTestResponse(
                ok=False,
                message=f"供应商「{provider_name}」未配置 API Key。",
                latency_ms=None,
            )

        t0 = time.perf_counter()
        try:
            text, _usage = client.chat_completion(
                [{"role": "user", "content": "Reply with OK"}],
                model=active_model,
                temperature=0.0,
                max_tokens=16,
                thinking_depth="off",
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)
            preview = text.strip().replace("\n", " ")[:40]
            return LLMProviderTestResponse(
                ok=True,
                message=f"连通成功（{active_model}）：{preview or 'OK'}",
                latency_ms=latency_ms,
            )
        except httpx.HTTPStatusError as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            detail = redact_secrets(exc.response.text[:160].strip())
            return LLMProviderTestResponse(
                ok=False,
                message=f"HTTP {exc.response.status_code}: {detail or exc.response.reason_phrase}",
                latency_ms=latency_ms,
            )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            return LLMProviderTestResponse(
                ok=False,
                message=f"连接失败：{redact_secrets(str(exc)[:160])}",
                latency_ms=latency_ms,
            )

    @staticmethod
    def _extract_model_ids(payload: object, *, is_gemini: bool = False) -> list[str]:
        if not isinstance(payload, dict):
            return []
        raw_items: list[object] = []
        if isinstance(payload.get("data"), list):
            raw_items = payload["data"]
        elif isinstance(payload.get("models"), list):
            raw_items = payload["models"]

        ids: list[str] = []
        for item in raw_items:
            if isinstance(item, str):
                ids.append(item)
                continue
            if not isinstance(item, dict):
                continue
            if is_gemini:
                methods = item.get("supportedGenerationMethods")
                if isinstance(methods, list) and "generateContent" not in methods:
                    continue
            mid = item.get("id") or item.get("name")
            if isinstance(mid, str) and mid.strip():
                cleaned = mid.strip()
                if is_gemini and cleaned.startswith("models/"):
                    cleaned = cleaned[len("models/") :]
                ids.append(cleaned)
        return _clean_models(ids)

    def discover_models(
        self, user_id: str, req: LLMProviderDiscoverModelsRequest
    ) -> LLMProviderDiscoverModelsResponse:
        try:
            base_url = self._validate_base_url(req.base_url)
        except AppError as exc:
            return LLMProviderDiscoverModelsResponse(
                ok=False,
                models=[],
                message=exc.message,
            )

        ptype = (req.provider_type or "openai_compatible").strip().lower()
        api_key = req.api_key.strip()
        if not api_key and req.provider_id:
            if req.provider_id == SYSTEM_ENV_PROVIDER_ID:
                api_key = self.settings.llm_api_key.strip()
            else:
                row = self._get_owned(user_id, req.provider_id)
                api_key = self._decrypt_key(row.api_key or "")

        if not api_key and not _allows_empty_key(ptype, base_url):
            return LLMProviderDiscoverModelsResponse(
                ok=False, models=[], message="请先填写 API Key 再获取可用模型列表。"
            )

        is_anthropic = ptype == "anthropic" or "api.anthropic.com" in base_url.lower()
        is_gemini = ptype == "gemini" or "generativelanguage.googleapis.com" in base_url.lower()
        is_ollama = ptype == "ollama" or ":11434" in base_url.lower()

        attempts: list[tuple[str, dict[str, str], dict[str, str], bool]] = []
        if is_anthropic:
            url = f"{base_url}/models" if base_url.endswith("/v1") else f"{base_url}/v1/models"
            attempts.append(
                (
                    url,
                    {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
                    {},
                    False,
                )
            )
        elif is_gemini:
            gem_url = (
                f"{base_url}/models"
                if base_url.endswith(("/v1", "/v1beta"))
                else f"{base_url}/v1beta/models"
            )
            attempts.append((gem_url, {}, {"key": api_key} if api_key else {}, True))
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            attempts.append((f"{base_url}/models", headers, {}, False))
        else:
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            attempts.append((f"{base_url}/models", headers, {}, False))
            if not base_url.endswith(("/v1", "/v2", "/v3", "/v4")):
                attempts.append((f"{base_url}/v1/models", headers, {}, False))
            if is_ollama:
                ollama_root = base_url[:-3] if base_url.endswith("/v1") else base_url
                attempts.append((f"{ollama_root}/api/tags", {}, {}, False))

        last_err = ""
        with httpx.Client(timeout=15.0, follow_redirects=True) as http_client:
            for url, headers, params, gem_flag in attempts:
                try:
                    resp = http_client.get(url, headers=headers, params=params)
                    if resp.status_code == 404:
                        last_err = f"HTTP 404 ({url})"
                        continue
                    resp.raise_for_status()
                    models = self._extract_model_ids(resp.json(), is_gemini=gem_flag)
                    if models:
                        return LLMProviderDiscoverModelsResponse(
                            ok=True,
                            models=models,
                            message=f"已自动获取 {len(models)} 个可用模型",
                        )
                    last_err = "接口返回成功，但模型列表为空。"
                except httpx.HTTPStatusError as exc:
                    detail = exc.response.text[:140].strip()
                    last_err = (
                        f"HTTP {exc.response.status_code}: {detail or exc.response.reason_phrase}"
                    )
                    if exc.response.status_code in (401, 403):
                        break
                except Exception as exc:
                    last_err = str(exc)[:140]

        return LLMProviderDiscoverModelsResponse(
            ok=False,
            models=[],
            message=f"未能自动获取模型列表（{last_err or '该接口可能不支持 /models'}），你仍可手动填写。",
        )
