"""Application configuration loaded from environment variables (.env)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 基础配置
    app_env: Literal["dev", "prod", "test"] = "dev"
    app_version: str = "0.2.0"
    app_embedded_worker: bool = True
    secret_key: str = "change-me-to-a-random-32-byte-string"
    database_url: str = "sqlite:///./data/app.db"
    data_dir: Path = Path("./data")
    frontend_dist_dir: Path | None = None
    registration_mode: Literal["open", "invite", "closed"] = "open"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # 认证与安全
    access_token_expire_minutes: int = 120
    refresh_token_expire_days: int = 14
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    api_key_encryption_key: str = ""
    allow_private_llm_endpoints: bool = True

    @property
    def effective_encryption_key(self) -> str:
        return self.api_key_encryption_key.strip() or self.secret_key

    @property
    def allow_private_outbound(self) -> bool:
        if self.app_env == "prod":
            return False
        return self.allow_private_llm_endpoints

    # 上传限制 (FR-03)
    max_upload_size_mb: int = 50
    max_upload_pages: int = 300
    max_batch_upload_files: int = 20

    # Qdrant 向量库
    qdrant_mode: Literal["embedded", "server"] = "embedded"
    qdrant_path: Path = Path("./data/qdrant")
    qdrant_url: str = "http://qdrant:6333"

    # PDF 解析（MinerU）
    parser_default: Literal["mineru_local", "mineru_cloud", "docling", "pymupdf_baseline"] = (
        "mineru_local"
    )
    mineru_backend: str = "pipeline"
    mineru_model_source: Literal["huggingface", "modelscope"] = "modelscope"
    mineru_cloud_token: str = ""
    parse_concurrency: int = 1
    order_repair: Literal["auto", "off"] = "auto"

    # LLM（OpenAI 兼容接口）
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_judge_base_url: str = ""
    llm_judge_api_key: str = ""
    llm_judge_model: str = ""
    vlm_model: str = ""

    # Embedding & Rerank
    embedding_provider: Literal["api", "local"] = "api"
    embedding_base_url: str = "https://api.siliconflow.cn/v1"
    embedding_api_key: str = ""
    embedding_model: str = "BAAI/bge-m3"

    rerank_provider: Literal["api", "local", "none"] = "api"
    rerank_base_url: str = "https://api.siliconflow.cn/v1"
    rerank_api_key: str = ""
    rerank_model: str = "BAAI/bge-reranker-v2-m3"

    # 切块与检索
    chunk_strategy: Literal["structure", "fixed"] = "structure"
    sparse_mode: Literal["bm25", "bge_m3", "none"] = "bm25"
    refusal_threshold: float = 0.35

    # Agentic 研究引擎（LangGraph）
    agent_default_mode: Literal["auto", "fast", "agentic"] = "auto"
    agent_max_steps: int = 6
    agent_token_budget: int = 16000
    agent_timeout_s: int = 45
    enable_external_ref_lookup: bool = True

    # Worker 队列参数
    worker_poll_interval_s: float = 1.0
    worker_heartbeat_interval_s: float = 15.0
    worker_stale_timeout_s: float = 120.0

    # 配额
    default_daily_qa_quota: int = Field(default=200, ge=1)
    default_daily_parse_pages_quota: int = Field(default=500, ge=1)

    # 在线演示沙盒护栏（本地开发默认关闭，云端演示容器按需开启）
    sandbox_mode: bool = False
    sandbox_retention_hours: int = Field(default=24, ge=0)
    sandbox_max_papers_per_user: int = Field(default=5, ge=0)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
