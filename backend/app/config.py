"""Application configuration loaded from environment variables."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed application settings."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "ScanAttend"
    APP_ENV: str = "development"
    SECRET_KEY: str = "dev-insecure-secret-change-in-production-32bytes"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'scanattend.db').as_posix()}"

    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    STORAGE_DIR: Path = BASE_DIR / "storage"
    IMAGE_RETENTION_DAYS: int = 30
    MAX_UPLOAD_MB: int = 15

    CONFIDENCE_THRESHOLD: float = 0.85
    RECOGNIZER_BACKEND: str = "cnn"  # cnn | trocr | tesseract
    MODEL_WEIGHTS_PATH: Path = BASE_DIR.parent / "ml" / "weights" / "mark_cnn.pt"

    RATE_LIMIT_REQUESTS: int = 120
    RATE_LIMIT_WINDOW_SECONDS: int = 60

    CONTINUO_UPLOADER_MODE: str = "file_export"  # file_export | http_api
    CONTINUO_API_BASE_URL: str = "https://continuo.example.edu/api/v1"
    CONTINUO_API_TOKEN: str = ""
    CONTINUO_EXPORT_DIR: Path = BASE_DIR / "storage" / "exports"
    CONTINUO_FORMAT_CONFIG: dict[str, Any] = {
        "columns": [
            {"source": "sl_no", "header": "Sl. No."},
            {"source": "usn", "header": "USN"},
            {"source": "student_name", "header": "Student Name"},
            {"source": "subject_code", "header": "Subject Code"},
            {"source": "session_date", "header": "Date"},
            {"source": "status", "header": "Attendance Status"},
            {"source": "source", "header": "Verification Source"},
        ],
        "present_value": "P",
        "absent_value": "AB",
        "date_format": "%Y-%m-%d",
        "sheet_name": "Continuo_Attendance",
    }

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    settings = Settings()
    settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    settings.CONTINUO_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    return settings
