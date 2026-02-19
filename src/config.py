from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # AWS
    aws_region: str = "us-east-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    s3_bucket_name: str = "content-safety-media"
    dynamodb_table_name: str = "content-metadata"

    # AssemblyAI
    assemblyai_api_key: str = ""

    # Sightengine
    sightengine_api_user: str = ""
    sightengine_api_secret: str = ""

    # Anthropic (Claude)
    anthropic_api_key: str = ""

    # App
    download_dir: str = "/tmp/downloads"
    log_level: str = "INFO"

    def ensure_download_dir(self) -> Path:
        path = Path(self.download_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
