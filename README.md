# Samachar Gujarat — High-Volume Search API

High-volume REST search API for a regional Gujarati news portal (**સમાચાર ગુજરાત**) over **105,000+ generated records**, featuring SQLite **FTS5 full-text search** (Gujarati + English), multi-facet filtering, sorting, **HMAC-signed keyset cursor pagination**, **JWT role-based authentication**, a consistent JSON error envelope, and a **tamper-evident immutable audit trail** for every state change.

- **Design Note:** [DESIGN.md](DESIGN.md)
- **EXPLAIN & Latency Benchmarks (105,000 rows):** [docs/explain-benchmark.md](docs/explain-benchmark.md)
- **OpenAPI Spec:** [docs/openapi.json](docs/openapi.json)
- **Postman Collection:** [docs/postman_collection.json](docs/postman_collection.json)
- **Screen Recording (Live API Demo):** [docs/api-demo.mp4](docs/api-demo.mp4)

---

## Performance Summary (105,000 Articles)

All queries stay well under the **100 ms** p95 SLA (see [docs/explain-benchmark.md](docs/explain-benchmark.md) for raw `EXPLAIN QUERY PLAN` output):

| Query Scenario | Avg (ms) | p95 (ms) | SLA |
| :--- | ---: | ---: | :--- |
| Latest published feed (page 1, 20 rows) | 0.099 | 0.112 | PASS |
| Category + district filter (`business` + `surat`) | 0.136 | 0.232 | PASS |
| Cursor page 2 (`(published_at, id)` row-value seek) | 0.214 | 0.237 | PASS |
| Most-viewed articles (`views_count DESC`) | 0.215 | 0.255 | PASS |
| Breaking news feed | 0.136 | 0.171 | PASS |
| FTS5 Gujarati full-text search (`અમદાવાદ ક્રિકેટ`) | 14.018 | 17.827 | PASS |
| FTS5 Gujarati BM25 relevance (`સુરત હીરા`) | 19.133 | 21.456 | PASS |
| Tag filter (`monsoon`) | 10.136 | 13.673 | PASS |

---

## Setup & Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/varungandhi29/gujarati-news-search-api.git
cd gujarati-news-search-api

# 2. Install dependencies
python -m pip install -e ".[dev]"

# 3. Run SQL migrations (idempotent)
PYTHONPATH=src python -m news_api.migrate

# 4. Seed 105,000 realistic Gujarati news records (~20s)
PYTHONPATH=src python -m news_api.seed --count 105000

# 5. Start the API server
PYTHONPATH=src uvicorn news_api.app:app --reload --port 8000
```

Interactive API docs:
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`

### Default Seeded Accounts

| Username | Password | Role | Permissions |
| :--- | :--- | :--- | :--- |
| `admin` | `Admin@2026` | `admin` | Full access, user creation, delete, system-wide audit logs |
| `editor` | `Editor@2026` | `editor` | Search, create/update/publish/archive articles, view article audit history |
| `reader` | `Reader@2026` | `reader` | Search, read articles, inspect facets |

---

## Endpoints

| Method | Path | Auth / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public | Service status & indexed article count |
| `POST` | `/api/v1/auth/login` | Public | Exchange username/password for JWT Bearer token |
| `GET` | `/api/v1/auth/me` | Authenticated | Current authenticated user profile |
| `POST` | `/api/v1/auth/users` | `admin` | Create user (audited) |
| `GET` | `/api/v1/facets` | Authenticated | Category & district counts |
| `GET` | `/api/v1/articles/search` | Authenticated | Full-text search (`q`), filters, sort, cursor pagination |
| `GET` | `/api/v1/articles/{id}` | Authenticated | Single article with full Gujarati body |
| `POST` | `/api/v1/articles` | `editor` / `admin` | Create article (audited) |
| `PATCH` | `/api/v1/articles/{id}` | `editor` / `admin` | Update/publish/archive article with optimistic `expected_version` (audited) |
| `DELETE` | `/api/v1/articles/{id}` | `admin` | Delete article (audited) |
| `GET` | `/api/v1/articles/{id}/audit-history` | `editor` / `admin` | Full change trail for an article |
| `GET` | `/api/v1/audit-logs` | `admin` | Query immutable system-wide audit log |

### Consistent Error Format

Every `400`, `401`, `403`, `404`, `409`, `422`, and `500` response uses one envelope:

```json
{
  "error": {
    "code": "INVALID_CURSOR",
    "message": "Cursor signature verification failed.",
    "details": null,
    "request_id": "req_a1b2c3d4e5f6",
    "timestamp": "2026-12-19T06:30:00.000000Z"
  }
}
```

### Immutable Audit Log

Every state change (`CREATE`, `UPDATE`, `PUBLISH`, `ARCHIVE`, `DELETE`) atomically records `actor` (`id`, `username`, `role`), `changed_at` (UTC), `previous_value` (full JSON snapshot), `new_value`, `changed_fields`, `request_id`, and `ip_address`. SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers prevent tampering with `audit_logs`.

---

## Testing & Benchmarks

```bash
# Run automated pytest suite (migrations, audit immutability, RBAC, FTS5, cursor stability)
python -m pytest -v --tb=short

# Run EXPLAIN QUERY PLAN & latency benchmark against the 105,000-row database
PYTHONPATH=src python scripts/benchmark.py

# Re-export OpenAPI JSON & Postman collection
PYTHONPATH=src python scripts/export_docs.py
```
