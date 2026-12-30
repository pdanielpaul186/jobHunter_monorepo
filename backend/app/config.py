from functools import lru_cache
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = str(Path(__file__).resolve().parents[2] / ".env")
_BACKEND_ENV = str(Path(__file__).resolve().parents[1] / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, _BACKEND_ENV, ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    APP_NAME: str = "Job Hunter"
    APP_VERSION: str = "0.1.0"
    JOBHUNTER_IMAGE_TAG: str = "local"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Database (local Docker Postgres + pgvector — no Supabase needed locally)
    DATABASE_URL: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5432/jobhunter"
    )
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 5

    # JWT Auth
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # CORS
    CORS_ORIGINS: list[str] = [
        "http://localhost:4200",
        "http://localhost:3000",
        "http://localhost:8080",
        "http://127.0.0.1:4200",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8080",
    ]

    # LLM backend: "ollama" locally, "groq" in cloud (set LLM_BACKEND=groq)
    LLM_BACKEND: str = "ollama"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    OLLAMA_EXTRACT_MODEL: str = "phi3:mini"
    OLLAMA_RESUME_MODEL: str = "llama3.2:3b"
    OLLAMA_PREP_MODEL: str = "qwen2.5:7b"
    OLLAMA_TIMEOUT: int = 120
    OLLAMA_NUM_CTX: int = 4096
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "llama-3.1-8b-instant"
    GROQ_FALLBACK_MODEL: str = "llama-3.3-70b-versatile"
    HF_API_TOKEN: Optional[str] = None
    HF_EMBED_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDINGS_ENABLED: bool = True
    REGISTRATION_MODE: str = "invite"
    ADMIN_EMAIL: Optional[str] = None
    ADMIN_PASSWORD: Optional[str] = None
    ADMIN_NAME: str = "Administrator"
    CRON_SECRET: Optional[str] = None
    ENABLE_SCHEDULER: bool = True
    EXTERNAL_CRON_ENABLED: bool = False

    # Scraper
    SCRAPE_LINKEDIN_ENABLED: bool = True
    SCRAPE_NAUKRI_ENABLED: bool = True
    SCRAPE_RATE_LIMIT_LINKEDIN: int = 60  # per hour (public guest API, background job)
    SCRAPE_RATE_LIMIT_NAUKRI: int = 20  # per hour
    SCRAPE_DELAY_MIN: float = 2.0
    SCRAPE_DELAY_MAX: float = 8.0
    SCRAPE_TIMEOUT: int = 30
    SCRAPE_MAX_RETRIES: int = 3
    SCRAPE_FREEZE_HOURS: int = 1

    # Scheduler: deadline mode when set (comma-separated "HH:MM" in
    # SCHEDULER_TIMEZONE — jobs guaranteed ready BY each time daily,
    # user-editable availability), else cron hours mode
    SCHEDULER_TIMEZONE: str = "UTC"
    SCRAPE_DEADLINE: Optional[str] = None
    SCRAPE_CRON_HOURS: str = "6,18"  # 6 AM and 6 PM UTC
    SCRAPE_TRIGGER_COOLDOWN_MINUTES: int = 10

    # Email via plain SMTP (open-source: Python stdlib smtplib).
    # Works with any provider — Gmail (app password), Outlook, or self-hosted.
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASS: Optional[str] = None
    SMTP_FROM: str = "noreply@jobhunter.local"
    SMTP_FROM_NAME: str = "Job Hunter"
    SMTP_STARTTLS: bool = True

    # OpenClaw Gateway (local)
    OPENCLAW_BASE_URL: str = "http://127.0.0.1:18789"
    OPENCLAW_WHATSAPP_ENABLED: bool = True

    # Resume Templates
    RESUME_TEMPLATES_DIR: str = "templates/resume"
    DEFAULT_RESUME_TEMPLATE: str = "modern"

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
