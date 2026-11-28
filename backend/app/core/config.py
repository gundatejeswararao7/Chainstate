from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ChainState"
    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # GitHub & Dataset Sync
    github_token: str = ""
    github_webhook_secret: str = ""
    payloads_repo: str = "swisskyrepo/PayloadsAllTheThings"

    # Paths
    data_dir: Path = BASE_DIR / "data"
    models_dir: Path = BASE_DIR / "models"
    reports_dir: Path = BASE_DIR / "reports"

    # Supabase (Phase 2+)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    # AWS (Phase 4+)
    aws_region: str = "us-east-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_external_id: str = ""

    # Gemini AI
    gemini_api_key: str = ""

    # Optional External ML Model Service (if training runs in a separate app)
    ml_service_url: str = ""

    # Queue
    redis_url: str = "redis://localhost:6379/0"


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.models_dir.mkdir(parents=True, exist_ok=True)
settings.reports_dir.mkdir(parents=True, exist_ok=True)
