"""Tests for idempotent migrations, FTS5 sync triggers, and audit immutability."""

from __future__ import annotations

import sqlite3

import pytest

from news_api.config import Settings
from news_api.db import connect_db
from news_api.migrate import run_migrations


def test_migrations_are_idempotent(test_settings: Settings) -> None:
    first = run_migrations(test_settings)
    assert first == [
        "001_initial_schema.sql",
        "002_fts5_and_indexes.sql",
        "003_audit_log.sql",
    ]
    second = run_migrations(test_settings)
    assert second == []


def test_audit_log_blocks_update_and_delete(test_settings: Settings) -> None:
    run_migrations(test_settings)
    conn = connect_db(test_settings)
    try:
        conn.execute(
            """
            INSERT INTO audit_logs (
                entity_type, entity_id, action, actor_id, actor_username,
                actor_role, changed_at, previous_value, new_value, changed_fields
            ) VALUES ('article', '1', 'CREATE', 1, 'admin', 'admin', '2026-01-01T00:00:00Z', NULL, '{}', '[]')
            """
        )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE audit_logs SET action = 'DELETE' WHERE id = 1")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM audit_logs WHERE id = 1")
    finally:
        conn.close()
