"""Runtime configuration for the Ingestion & Indexing Pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Storage & workspace paths
    data_dir: Path = Field(default=Path(".nav_data"), alias="NAV_DATA_DIR")
    ephemeral_root: Path = Field(default=Path(".nav_workspaces"), alias="NAV_EPHEMERAL_ROOT")
    keep_workspace: bool = Field(default=False, alias="NAV_KEEP_WORKSPACE")

    # GitHub App / OAuth
    github_app_id: str | None = Field(default=None, alias="GITHUB_APP_ID")
    github_app_private_key_path: Path | None = Field(default=None, alias="GITHUB_APP_PRIVATE_KEY_PATH")
    github_client_id: str | None = Field(default=None, alias="GITHUB_CLIENT_ID")
    github_client_secret: str | None = Field(default=None, alias="GITHUB_CLIENT_SECRET")
    github_oauth_redirect_uri: str = Field(
        default="http://localhost:8000/auth/github/callback",
        alias="GITHUB_OAUTH_REDIRECT_URI",
    )
    github_token: str | None = Field(default=None, alias="GITHUB_TOKEN")

    # LLM settings
    llm_provider: Literal["auto", "openai", "gemini", "anthropic", "offline"] = Field(
        default="auto", alias="NAV_LLM_PROVIDER"
    )
    llm_fast_model: str = Field(default="gpt-4o-mini", alias="NAV_LLM_FAST_MODEL")
    llm_smart_model: str = Field(default="gpt-4o", alias="NAV_LLM_SMART_MODEL")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")

    # Embedding & vector backend settings
    embedding_provider: Literal["auto", "openai", "gemini", "offline"] = Field(
        default="auto", alias="NAV_EMBEDDING_PROVIDER"
    )
    embedding_model: str = Field(default="text-embedding-3-small", alias="NAV_EMBEDDING_MODEL")
    embedding_dim: int = Field(default=384, alias="NAV_EMBEDDING_DIM")
    vector_backend: Literal["auto", "lancedb", "sqlite_numpy"] = Field(
        default="auto", alias="NAV_VECTOR_BACKEND"
    )

    # Pipeline tuning
    churn_commit_limit: int = Field(default=500, alias="NAV_CHURN_COMMIT_LIMIT")
    max_file_size_bytes: int = Field(default=524_288, alias="NAV_MAX_FILE_SIZE_BYTES")
    summary_concurrency: int = Field(default=6, alias="NAV_SUMMARY_CONCURRENCY")
    target_domain_min: int = 4
    target_domain_max: int = 8

    def ensure_dirs(self) -> None:
        """Create required persistent and ephemeral directories."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.ephemeral_root.mkdir(parents=True, exist_ok=True)
