"""Runtime configuration for the Samachar Gujarat Search API."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    db_path: str = os.getenv("NEWS_DB_PATH", str(PROJECT_ROOT / "data" / "samachar_gujarat.db"))
    migrations_dir: Path = PROJECT_ROOT / "migrations"
    jwt_secret: str = os.getenv("NEWS_JWT_SECRET", "samachar-gujarat-dev-secret-change-in-prod-2026")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = int(os.getenv("NEWS_JWT_EXPIRE_MINUTES", "480"))
    cursor_secret: str = os.getenv("NEWS_CURSOR_SECRET", "samachar-gujarat-cursor-hmac-secret-2026")
    sqlite_busy_timeout_ms: int = 10_000
    default_page_size: int = 20
    max_page_size: int = 100
