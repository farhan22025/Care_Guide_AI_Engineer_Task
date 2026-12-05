from pydantic import Field, model_validator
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
    job_lease_seconds: int = Field(default=600, gt=0)
    job_heartbeat_seconds: int = Field(default=60, gt=0)
    rate_limit: str = "60/minute"
    upload_dir: str = "/data/uploads"

    @model_validator(mode="after")
    def validate_job_lease_timing(self) -> "Settings":
        if self.job_heartbeat_seconds >= self.job_lease_seconds:
            raise ValueError("JOB_HEARTBEAT_SECONDS must be less than JOB_LEASE_SECONDS")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
