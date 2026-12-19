-- Migration 003: Immutable audit trail for every state change

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('CREATE', 'UPDATE', 'PUBLISH', 'ARCHIVE', 'DELETE')),
    actor_id INTEGER NULL,
    actor_username TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    previous_value TEXT NULL,
    new_value TEXT NULL,
    changed_fields TEXT NOT NULL,
    request_id TEXT NULL,
    ip_address TEXT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_entity
    ON audit_logs (entity_type, entity_id, changed_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_audit_actor
    ON audit_logs (actor_username, changed_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_audit_changed_at
    ON audit_logs (changed_at DESC, id DESC);

-- Enforce strict immutability: audit records cannot be mutated or deleted.
CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit_logs is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
BEFORE DELETE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit_logs is append-only and cannot be deleted');
END;
