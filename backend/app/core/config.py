from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "ContextOS"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    DATABASE_URL: str = "sqlite:///./contextos.db"
    TEST_DATABASE_URL: str = "sqlite:///./test.db"
    SECRET_KEY: str | None = None
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    EMBEDDING_PROVIDER: Literal["deterministic", "semantic"] = "deterministic"
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    VALIDATION_MAX_AGE_HOURS: int = 168
    VALIDATION_MIN_RELEVANCE_SCORE: float = 0.2
    VALIDATION_NEAR_DUPLICATE_THRESHOLD: float = 0.8
    VALIDATION_MIN_QUERY_COVERAGE: float = 0.5
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
