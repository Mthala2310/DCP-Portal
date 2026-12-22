"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    """Central settings for FastAPI server, GAS integration, and caching."""

    def __init__(self) -> None:
        self.APP_ENV: str = os.getenv("APP_ENV", "development").strip()
        self.APP_TITLE: str = os.getenv(
            "APP_TITLE", "DCP Portal — Dept. IT DCP | Divisi IT APS"
        ).strip()
        self.GAS_URL: str = os.getenv("GAS_URL", "").strip()
        self.GAS_API_KEY: str = os.getenv("GAS_API_KEY", "").strip()
        database_path = Path(os.getenv("SQLITE_PATH", "data/dcp_portal.db")).expanduser()
        self.SQLITE_PATH: Path = BASE_DIR / database_path
        self.CACHE_TTL_ACTIVE: int = int(os.getenv("CACHE_TTL_ACTIVE", "180"))
        self.CACHE_TTL_STATIC: int = int(os.getenv("CACHE_TTL_STATIC", "900"))

    @property
    def is_prod(self) -> bool:
        return self.APP_ENV.lower() in {"production", "prod"}

    @property
    def has_gas(self) -> bool:
        return bool(self.GAS_URL and self.GAS_API_KEY)


@lru_cache
def get_settings() -> Settings:
    return Settings()
