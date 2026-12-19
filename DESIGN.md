# Design Note — Samachar Gujarat High-Volume Search API

**Context:** Stage 2 · API & Data Layer for a regional Gujarati news portal (**સમાચાર ગુજરાત / Samachar Gujarat**).  
**Scale Target:** 105,000+ realistic Gujarati articles with sub-100 ms full-text search, multi-facet filtering, deterministic sorting, keyset cursor pagination, authentication, and an immutable audit trail on every state change.

---

## 1. Database Schema & Migrations

Migrations live in `migrations/` and run idempotently via `python -m news_api.migrate`, tracked in `schema_migrations`:

- `001_initial_schema.sql`: Core relational tables (`users`, `articles`, `tags`, `article_tags`).
- `002_fts5_and_indexes.sql`: SQLite **FTS5** virtual table (`articles_fts` with `unicode61` tokenizer for Gujarati + Latin text), sync triggers (`ai`/`au`/`ad`), and composite covering B-tree indexes.
- `003_audit_log.sql`: Immutable `audit_logs` table with `BEFORE UPDATE` and `BEFORE DELETE` triggers that abort any tampering attempt.

### Key Tables
| Table | Purpose |
| :--- | :--- |
| `users` | Auth accounts with `role` (`reader`, `editor`, `admin`) and salted PBKDF2-SHA256 password hash |
| `articles` | News articles with Gujarati/English headlines, summary, body, `category`, `district`, `author`, `status`, `views_count`, `is_breaking`, `published_at`, `version` |
| `tags` / `article_tags` | Normalized many-to-many tags for topic filtering |
| `articles_fts` | External-content FTS5 index over `headline_gu`, `headline_en`, `summary_gu`, `body_gu` |
| `audit_logs` | Append-only log storing `entity_type`, `entity_id`, `action`, `actor_id`, `actor_username`, `actor_role`, `changed_at`, `previous_value` (JSON), `new_value` (JSON), `changed_fields` (JSON), `request_id`, `ip_address` |

### Indexing Strategy (Target: < 100 ms on 105k+ rows)
- `idx_articles_status_published_id` → default latest published feed & keyset cursor
- `idx_articles_cat_dist_status_pub_id` → combined category + district + status feed
- `idx_articles_category_status_pub_id` → category filtering
- `idx_articles_district_status_pub_id` → district filtering
- `idx_articles_status_views_id` → popularity (`views_count`) sort & cursor
- `idx_articles_breaking_status_pub_id` → breaking-news widget
- `articles_fts` → BM25 full-text search across Gujarati and English text
- `idx_audit_entity` & `idx_audit_actor` → fast audit history inspection

---

## 2. Stable Cursor Pagination

Instead of slow `OFFSET N` scans (which degrade linearly and drift when breaking news arrives), pagination uses opaque base64url-encoded keyset cursors containing:
- `sort_by` (`published_at`, `views_count`, or `relevance`)
- `sort_dir` (`desc` or `asc`)
- `sort_value` (last row's sort key)
- `id` (deterministic tie-breaker primary key)

Each cursor is validated against the active request's `sort_by` and `sort_dir` (and signed with HMAC-SHA256 using the server secret). Tampered or mismatched cursors fail cleanly with `400 INVALID_CURSOR`.

---

## 3. Immutable Auditability (Every State Change)

Every mutating operation (`CREATE`, `UPDATE`, `PUBLISH`, `ARCHIVE`, `DELETE` on articles, plus user creation/role changes) executes inside a **single atomic transaction**:
1. Captures `previous_value` JSON snapshot (for updates/status transitions/deletes).
2. Applies the change (with optimistic `version` check on updates to prevent lost edits).
3. Captures `new_value` JSON snapshot and computes `changed_fields`.
4. Inserts the row into `audit_logs` with authenticated actor (`actor_id`, `actor_username`, `actor_role`), UTC timestamp (`changed_at`), `request_id`, and client IP.

Database-level triggers (`trg_audit_logs_no_update`, `trg_audit_logs_no_delete`) block modification or deletion even from direct SQL clients.

---

## 4. Security & Consistent Errors

- JWT Bearer authentication (HS256, `exp` claim, `PyJWT`) with role-based access control (`reader` < `editor` < `admin`).
- Passwords hashed with per-user random salt + PBKDF2-HMAC-SHA256 (`200,000` iterations).
- Uniform error envelope across validation (`422`), auth (`401`/`403`), cursor/query (`400`), not found (`404`), conflict (`409`), and server errors (`500`):
  `{ "error": { "code", "message", "details", "request_id", "timestamp" } }`.
