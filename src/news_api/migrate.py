"""Idempotent SQL schema migration runner."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .config import Settings
from .db import connect_db
from .errors import utc_now_iso


def run_migrations(settings: Settings | None = None, *, conn: sqlite3.Connection | None = None) -> list[str]:
    cfg = settings or Settings()
    owns_conn = conn is None
    db = conn or connect_db(cfg)
    applied: list[str] = []
    try:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        done = {
            row["version"]
            for row in db.execute("SELECT version FROM schema_migrations").fetchall()
        }
        migration_files = sorted(Path(cfg.migrations_dir).glob("*.sql"))
        for path in migration_files:
            version = path.name
            if version in done:
                continue
            sql = path.read_text(encoding="utf-8")
            db.executescript(sql)
            db.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, utc_now_iso()),
            )
            applied.append(version)
        return applied
    finally:
        if owns_conn:
            db.close()


if __name__ == "__main__":
    executed = run_migrations()
    if executed:
        print("Applied migrations:", ", ".join(executed))
    else:
        print("Database schema is already up to date.")
