"""SQLite connection factory tuned for high-volume full-text read performance."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .config import Settings


def connect_db(settings: Settings, *, readonly: bool = False) -> sqlite3.Connection:
    db_path = settings.db_path
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    if readonly and db_path != ":memory:":
        uri = Path(db_path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=settings.sqlite_busy_timeout_ms / 1000.0, check_same_thread=False)
    else:
        conn = sqlite3.connect(
            db_path,
            timeout=settings.sqlite_busy_timeout_ms / 1000.0,
            isolation_level=None,  # explicit transaction control
            check_same_thread=False,
        )

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(f"PRAGMA busy_timeout = {int(settings.sqlite_busy_timeout_ms)};")
    if db_path != ":memory:":
        if not readonly:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA cache_size = -64000;")  # 64 MB page cache
        conn.execute("PRAGMA temp_store = MEMORY;")
        conn.execute("PRAGMA mmap_size = 268435456;")  # 256 MB mmap for fast indexed reads
    return conn
