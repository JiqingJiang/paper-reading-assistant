"""Tests for multi-provider LLM configuration, API key masking, and runtime resolution."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.models import UserORM
from app.domain.llm_provider import LLMProviderCreateRequest, LLMProviderUpdateRequest
from app.services.llm_provider_service import (
    SYSTEM_ENV_PROVIDER_ID,
    LLMProviderService,
    mask_api_key,
)


def _make_session() -> tuple[Session, str]:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    user = UserORM(
        id="user-test-1",
        email="tester@example.com",
        password_hash="hash",
        display_name="Tester",
        role="user",
    )
    db.add(user)
    db.commit()
    return db, user.id


def test_mask_api_key() -> None:
    assert mask_api_key("") == ""
    assert mask_api_key("sk-1234567890abcd") == "sk-1••••abcd"
    assert mask_api_key("abc") == "••••"


def test_provider_crud_default_and_runtime_resolution() -> None:
    db, user_id = _make_session()
    settings = Settings(
        llm_base_url="https://env.example.com/v1",
        llm_api_key="sk-env-secret-9999",
        llm_model="env-model",
    )
    svc = LLMProviderService(db, settings)

    # Initial list includes system:env as default
    initial = svc.list_providers(user_id)
    assert len(initial) == 1
    assert initial[0].id == SYSTEM_ENV_PROVIDER_ID
    assert initial[0].is_default is True
    assert initial[0].api_key_masked == "sk-e••••9999"

    # Create DeepSeek provider as default
    ds = svc.create_provider(
        user_id,
        LLMProviderCreateRequest(
            name="DeepSeek 官方",
            provider_type="deepseek",
            base_url="https://api.deepseek.com/v1/",
            api_key="sk-deepseek-secret-1234",
            models=["deepseek-chat", "deepseek-reasoner"],
            default_model="deepseek-chat",
            is_default=True,
        ),
    )
    assert ds.has_api_key is True
    assert ds.api_key_masked == "sk-d••••1234"
    assert "secret" not in ds.api_key_masked
    assert ds.base_url == "https://api.deepseek.com/v1"
    assert ds.is_default is True

    # Create local Ollama provider without API key
    ollama = svc.create_provider(
        user_id,
        LLMProviderCreateRequest(
            name="本地 Ollama",
            provider_type="ollama",
            base_url="http://localhost:11434/v1",
            api_key="",
            models=["qwen2.5:14b", "llama3.1:8b"],
            default_model="qwen2.5:14b",
            is_default=False,
        ),
    )
    assert ollama.has_api_key is False

    # Default resolution picks DeepSeek
    client, model, label = svc.resolve_runtime_llm(user_id)
    assert model == "deepseek-chat"
    assert label == "DeepSeek 官方"
    assert client.active_base_url == "https://api.deepseek.com/v1"
    assert client.active_api_key == "sk-deepseek-secret-1234"

    # Explicit selection picks Ollama with custom model and allows empty key
    ol_client, ol_model, ol_label = svc.resolve_runtime_llm(
        user_id, provider_id=ollama.id, model="llama3.1:8b"
    )
    assert ol_model == "llama3.1:8b"
    assert ol_label == "本地 Ollama"
    assert ol_client.is_configured is True

    # Update name without passing api_key preserves existing api_key
    updated = svc.update_provider(
        user_id, ds.id, LLMProviderUpdateRequest(name="DeepSeek Pro", disable_thinking=True)
    )
    assert updated.name == "DeepSeek Pro"
    assert updated.api_key_masked == "sk-d••••1234"
    assert updated.disable_thinking is True

    # Switch default back to system:env
    env_def = svc.set_default(user_id, SYSTEM_ENV_PROVIDER_ID)
    assert env_def.id == SYSTEM_ENV_PROVIDER_ID
    assert env_def.is_default is True
    env_client, env_model, _ = svc.resolve_runtime_llm(user_id)
    assert env_model == "env-model"
    assert env_client.active_base_url == "https://env.example.com/v1"

    # Delete Ollama provider
    svc.delete_provider(user_id, ollama.id)
    remaining_ids = [p.id for p in svc.list_providers(user_id)]
    assert ollama.id not in remaining_ids
    assert ds.id in remaining_ids
    db.close()


def test_litellm_kwargs_routing_and_thinking_depth() -> None:
    from app.adapters.llm.client import LLMClient

    settings = Settings()

    # 1. Native Anthropic Claude with high thinking depth
    claude = LLMClient(
        settings,
        provider_type="anthropic",
        base_url="https://api.anthropic.com",
        api_key="sk-ant-test",
        model="claude-3-7-sonnet-20250219",
    )
    kw_claude = claude.build_litellm_kwargs(
        [{"role": "user", "content": "hi"}], thinking_depth="high", max_tokens=2048
    )
    assert kw_claude["model"] == "anthropic/claude-3-7-sonnet-20250219"
    assert "api_base" not in kw_claude
    assert kw_claude["reasoning_effort"] == "high"
    assert kw_claude["max_tokens"] >= 8192
    assert kw_claude["drop_params"] is True

    # 2. Native Google Gemini with medium thinking depth & off
    gemini = LLMClient(
        settings,
        provider_type="gemini",
        base_url="https://generativelanguage.googleapis.com",
        api_key="AIza-test",
        model="gemini-2.5-pro",
    )
    kw_gem_med = gemini.build_litellm_kwargs(
        [{"role": "user", "content": "hi"}], thinking_depth="medium"
    )
    assert kw_gem_med["model"] == "gemini/gemini-2.5-pro"
    assert kw_gem_med["reasoning_effort"] == "medium"
    kw_gem_off = gemini.build_litellm_kwargs(
        [{"role": "user", "content": "hi"}], thinking_depth="off"
    )
    assert kw_gem_off["reasoning_effort"] == "disable"

    # 3. Zhipu GLM toggles extra_body.thinking cleanly
    zhipu = LLMClient(
        settings,
        provider_type="zhipu",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        api_key="zhipu-key",
        model="glm-4.5",
    )
    kw_z_off = zhipu.build_litellm_kwargs(
        [{"role": "user", "content": "hi"}], thinking_depth="off"
    )
    assert kw_z_off["model"] == "openai/glm-4.5"
    assert kw_z_off["api_base"] == "https://open.bigmodel.cn/api/paas/v4"
    assert kw_z_off["extra_body"] == {"thinking": {"type": "disabled"}}

    kw_z_high = zhipu.build_litellm_kwargs(
        [{"role": "user", "content": "hi"}], thinking_depth="high"
    )
    assert kw_z_high["extra_body"] == {"thinking": {"type": "enabled"}}
    assert kw_z_high["reasoning_effort"] == "high"

