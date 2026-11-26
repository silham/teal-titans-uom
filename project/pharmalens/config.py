"""Runtime configuration, read from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str = "postgresql://pharmalens:pharmalens@localhost:55432/pharmalens"
    pharmalens_data_dir: Path = _REPO_ROOT / "data"
    pharmalens_upload_dir: Path = _REPO_ROOT / "uploads"

    session_secret: str = "dev-only-secret-change-me"
    cookie_secure: bool = False
    session_hours: int = 12
    demo_staff_password: str = "staff"
    demo_pharmacist_password: str = "pharmacist"

    extractor_provider: str = "mock"
    anthropic_api_key: str = ""
    anthropic_model: str = ""
    openai_api_key: str = ""
    openai_model: str = ""
    gemini_api_key: str = ""
    gemini_model: str = ""
    extraction_daily_cap: int = 50
    # Longest image edge sent to a provider; boxes are returned in these pixels.
    extraction_max_edge: int = 1568

    @property
    def data_dir(self) -> Path:
        return Path(self.pharmalens_data_dir)

    @property
    def upload_dir(self) -> Path:
        return Path(self.pharmalens_upload_dir)


@lru_cache
def get_settings() -> Settings:
    return Settings()
