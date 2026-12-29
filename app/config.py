"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MEMPRIV_", extra="ignore")

    database_url: str | None = None        # None: in-memory store (tests, local demo)
    model_provider: str = "offline"        # the fact extractor is rule-based; no LLM adapter in this project
    aws_region: str = "us-east-1"
    memory_table: str = "agent-memory"     # DynamoDB table with TTL on `expires_epoch` (AWS adapter only)
    retention_days: int = 30               # default retention for a memory item
    delete_window_hours: float = 24.0      # PRD: deletion completes within 24 hours of the request


@lru_cache
def get_settings() -> Settings:
    return Settings()
