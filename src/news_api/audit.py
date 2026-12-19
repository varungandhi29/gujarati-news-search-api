"""Immutable audit trail writer and query helpers."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .errors import utc_now_iso
from .security import AuthenticatedUser


def compute_changed_fields(previous: dict[str, Any] | None, current: dict[str, Any] | None) -> list[str]:
    if previous is None and current is not None:
        return sorted(current.keys())
    if current is None and previous is not None:
        return sorted(previous.keys())
    if previous is None and current is None:
        return []
    assert previous is not None and current is not None
    keys = set(previous.keys()) | set(current.keys())
    return sorted(k for k in keys if previous.get(k) != current.get(k))


def write_audit_log(
    conn: sqlite3.Connection,
    *,
    entity_type: str,
    entity_id: str | int,
    action: str,
    actor: AuthenticatedUser,
    previous_value: dict[str, Any] | None,
    new_value: dict[str, Any] | None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> int:
    """Persist an immutable audit row inside the caller's active transaction."""
    changed_fields = compute_changed_fields(previous_value, new_value)
    cursor = conn.execute(
        """
        INSERT INTO audit_logs (
            entity_type, entity_id, action,
            actor_id, actor_username, actor_role,
            changed_at, previous_value, new_value,
            changed_fields, request_id, ip_address
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entity_type,
            str(entity_id),
            action,
            actor.user_id,
            actor.username,
            actor.role,
            utc_now_iso(),
            json.dumps(previous_value, ensure_ascii=False) if previous_value is not None else None,
            json.dumps(new_value, ensure_ascii=False) if new_value is not None else None,
            json.dumps(changed_fields, ensure_ascii=False),
            request_id,
            ip_address,
        ),
    )
    return int(cursor.lastrowid)


def row_to_audit_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "action": row["action"],
        "actor": {
            "id": row["actor_id"],
            "username": row["actor_username"],
            "role": row["actor_role"],
        },
        "changed_at": row["changed_at"],
        "previous_value": json.loads(row["previous_value"]) if row["previous_value"] is not None else None,
        "new_value": json.loads(row["new_value"]) if row["new_value"] is not None else None,
        "changed_fields": json.loads(row["changed_fields"]),
        "request_id": row["request_id"],
        "ip_address": row["ip_address"],
    }
