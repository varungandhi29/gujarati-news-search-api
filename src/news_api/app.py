"""FastAPI application for Samachar Gujarat High-Volume Search API."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .audit import write_audit_log
from .config import Settings
from .db import connect_db
from .errors import (
    ApiError,
    ConflictError,
    UnauthorizedError,
    utc_now_iso,
)
from .migrate import run_migrations
from .models import (
    ArticleCreateRequest,
    ArticleStatus,
    ArticleUpdateRequest,
    Category,
    District,
    LoginRequest,
    RegisterUserRequest,
    SortBy,
    SortDir,
    TokenResponse,
)
from .repository import NewsRepository
from .security import (
    AuthenticatedUser,
    create_access_token,
    decode_access_token,
    hash_password,
    require_roles,
    verify_password,
)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    run_migrations(cfg)
    repo = NewsRepository(cfg)

    app = FastAPI(
        title="Samachar Gujarat — High-Volume Search API",
        version="1.0.0",
        description=(
            "Regional Gujarati news portal (**સમાચાર ગુજરાત**) REST API over 100,000+ indexed "
            "records featuring FTS5 full-text search, multi-facet filtering, HMAC-signed keyset "
            "cursor pagination, JWT role-based authentication, and an immutable audit log on "
            "every state change."
        ),
        openapi_tags=[
            {"name": "System", "description": "Health check and dataset facets"},
            {"name": "Auth", "description": "JWT login, registration, and current user"},
            {"name": "Articles", "description": "Full-text search, cursor pagination, and CRUD"},
            {"name": "Audit", "description": "Immutable state-change audit history"},
        ],
    )
    app.state.settings = cfg
    app.state.repository = repo

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:12]}")
        return JSONResponse(status_code=exc.status_code, content=exc.to_envelope(req_id))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:12]}")
        details = [
            {"field": ".".join(str(p) for p in err.get("loc", [])), "message": err.get("msg", "")}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "details": details,
                    "request_id": req_id,
                    "timestamp": utc_now_iso(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, _: Exception) -> JSONResponse:
        req_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:12]}")
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected server error occurred.",
                    "details": None,
                    "request_id": req_id,
                    "timestamp": utc_now_iso(),
                }
            },
        )

    def get_current_user(authorization: str | None = Header(default=None)) -> AuthenticatedUser:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise UnauthorizedError(
                "Missing or malformed Authorization Bearer token.",
                code="MISSING_TOKEN",
            )
        token = authorization.split(" ", 1)[1].strip()
        return decode_access_token(token, cfg)

    @app.get("/health", tags=["System"], summary="Service health & indexed record count")
    def health() -> dict[str, Any]:
        conn = connect_db(cfg, readonly=True)
        try:
            count = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
            audit_count = int(conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0])
        finally:
            conn.close()
        return {
            "status": "ok",
            "service": "samachar-gujarat-search-api",
            "articles_indexed": count,
            "audit_events": audit_count,
            "timestamp": utc_now_iso(),
        }

    @app.post("/api/v1/auth/login", response_model=TokenResponse, tags=["Auth"], summary="Authenticate and obtain JWT")
    def login(payload: LoginRequest) -> TokenResponse:
        conn = connect_db(cfg, readonly=True)
        try:
            row = conn.execute(
                "SELECT id, username, full_name, role, password_hash, is_active FROM users WHERE username = ?",
                (payload.username.strip().lower(),),
            ).fetchone()
        finally:
            conn.close()
        if row is None or not int(row["is_active"]) or not verify_password(payload.password, row["password_hash"]):
            raise UnauthorizedError("Invalid username or password.", code="INVALID_CREDENTIALS")

        user = AuthenticatedUser(
            user_id=int(row["id"]),
            username=row["username"],
            full_name=row["full_name"],
            role=row["role"],
        )
        token, expires_in = create_access_token(user, cfg)
        return TokenResponse(
            access_token=token,
            expires_in=expires_in,
            user={
                "id": user.user_id,
                "username": user.username,
                "full_name": user.full_name,
                "role": user.role,
            },
        )

    @app.get("/api/v1/auth/me", tags=["Auth"], summary="Inspect authenticated user profile")
    def whoami(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "id": user.user_id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
        }

    @app.post("/api/v1/auth/users", status_code=201, tags=["Auth"], summary="Create user (admin only, audited)")
    def register_user(
        request: Request,
        payload: RegisterUserRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        require_roles(user, ["admin"])
        conn = connect_db(cfg)
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute(
                    """
                    INSERT INTO users (username, full_name, role, password_hash, is_active, created_at)
                    VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    (
                        payload.username.strip().lower(),
                        payload.full_name.strip(),
                        payload.role.value,
                        hash_password(payload.password),
                        utc_now_iso(),
                    ),
                )
            except Exception as exc:
                if "UNIQUE" in str(exc).upper():
                    raise ConflictError(f"Username '{payload.username}' already exists.") from exc
                raise
            new_user_id = int(cur.lastrowid)
            new_snapshot = {
                "id": new_user_id,
                "username": payload.username.strip().lower(),
                "full_name": payload.full_name.strip(),
                "role": payload.role.value,
                "is_active": True,
            }
            write_audit_log(
                conn,
                entity_type="user",
                entity_id=new_user_id,
                action="CREATE",
                actor=user,
                previous_value=None,
                new_value=new_snapshot,
                request_id=request.state.request_id,
                ip_address=request.client.host if request.client else None,
            )
            conn.execute("COMMIT")
            return new_snapshot
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @app.get("/api/v1/facets", tags=["System"], summary="Category and district distribution facets")
    def get_facets(_: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
        conn = connect_db(cfg, readonly=True)
        try:
            return repo.get_facets(conn)
        finally:
            conn.close()

    @app.get("/api/v1/articles/search", tags=["Articles"], summary="Full-text search with filters, sorting & cursor pagination")
    def search_articles(
        q: str | None = Query(default=None, max_length=200, description="Gujarati or English full-text query"),
        category: Category | None = Query(default=None),
        district: District | None = Query(default=None),
        status: ArticleStatus | None = Query(default=ArticleStatus.published),
        tag: str | None = Query(default=None, max_length=64),
        author: str | None = Query(default=None, max_length=120),
        is_breaking: bool | None = Query(default=None),
        date_from: str | None = Query(default=None, description="ISO-8601 UTC lower bound"),
        date_to: str | None = Query(default=None, description="ISO-8601 UTC upper bound"),
        min_views: int | None = Query(default=None, ge=0),
        sort_by: SortBy = Query(default=SortBy.published_at),
        sort_dir: SortDir = Query(default=SortDir.desc),
        cursor: str | None = Query(default=None, description="Opaque HMAC-signed cursor from previous page"),
        limit: int = Query(default=20, ge=1, le=100),
        _: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        conn = connect_db(cfg, readonly=True)
        try:
            return repo.search_articles(
                conn,
                q=q,
                category=category.value if category else None,
                district=district.value if district else None,
                status=status.value if status else None,
                tag=tag,
                author=author,
                is_breaking=is_breaking,
                date_from=date_from,
                date_to=date_to,
                min_views=min_views,
                sort_by=sort_by,
                sort_dir=sort_dir,
                cursor=cursor,
                limit=limit,
            )
        finally:
            conn.close()

    @app.get("/api/v1/articles/{article_id}", tags=["Articles"], summary="Fetch a single article with full Gujarati body")
    def get_article(
        article_id: int,
        _: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        conn = connect_db(cfg, readonly=True)
        try:
            return repo.get_article(conn, article_id)
        finally:
            conn.close()

    @app.post("/api/v1/articles", status_code=201, tags=["Articles"], summary="Create article (editor/admin, audited)")
    def create_article(
        request: Request,
        payload: ArticleCreateRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        require_roles(user, ["editor", "admin"])
        conn = connect_db(cfg)
        try:
            return repo.create_article(
                conn,
                payload,
                actor=user,
                request_id=request.state.request_id,
                ip_address=request.client.host if request.client else None,
            )
        finally:
            conn.close()

    @app.patch("/api/v1/articles/{article_id}", tags=["Articles"], summary="Update/publish/archive article (editor/admin, audited)")
    def update_article(
        request: Request,
        article_id: int,
        payload: ArticleUpdateRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        require_roles(user, ["editor", "admin"])
        conn = connect_db(cfg)
        try:
            return repo.update_article(
                conn,
                article_id,
                payload,
                actor=user,
                request_id=request.state.request_id,
                ip_address=request.client.host if request.client else None,
            )
        finally:
            conn.close()

    @app.delete("/api/v1/articles/{article_id}", tags=["Articles"], summary="Delete article (admin only, audited)")
    def delete_article(
        request: Request,
        article_id: int,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        require_roles(user, ["admin"])
        conn = connect_db(cfg)
        try:
            return repo.delete_article(
                conn,
                article_id,
                actor=user,
                request_id=request.state.request_id,
                ip_address=request.client.host if request.client else None,
            )
        finally:
            conn.close()

    @app.get("/api/v1/articles/{article_id}/audit-history", tags=["Audit"], summary="Full audit trail for one article")
    def get_article_audit_history(
        article_id: int,
        limit: int = Query(default=50, ge=1, le=200),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        require_roles(user, ["editor", "admin"])
        conn = connect_db(cfg, readonly=True)
        try:
            entries = repo.list_audit_logs(conn, entity_type="article", entity_id=str(article_id), limit=limit)
            return {"article_id": article_id, "count": len(entries), "items": entries}
        finally:
            conn.close()

    @app.get("/api/v1/audit-logs", tags=["Audit"], summary="Query immutable system-wide audit logs (admin only)")
    def list_audit_logs(
        entity_type: str | None = Query(default=None),
        entity_id: str | None = Query(default=None),
        actor_username: str | None = Query(default=None),
        action: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        require_roles(user, ["admin"])
        conn = connect_db(cfg, readonly=True)
        try:
            entries = repo.list_audit_logs(
                conn,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_username=actor_username,
                action=action,
                limit=limit,
            )
            return {"count": len(entries), "items": entries}
        finally:
            conn.close()

    return app


app = create_app()
