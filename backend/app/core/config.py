from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "development"
    api_key: str = "change-me-dev-key"
    database_url: str = "postgresql+psycopg://docint:docint@db:5432/docint"
    llm_provider: str = "none"
    llm_model: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    cors_origins: str = "http://localhost:8080,http://127.0.0.1:8080"
    max_upload_mb: int = 50
    max_pages: int = 2000
    ocr_workers: int = 0
    rate_limit: str = "60/minute"
    upload_dir: str = "/data/uploads"

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
