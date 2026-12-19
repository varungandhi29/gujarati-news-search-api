"""Indexed search, keyset cursor pagination, CRUD, and audit query repository."""

from __future__ import annotations

import sqlite3
import time
from typing import Any

from .audit import row_to_audit_dict, write_audit_log
from .config import Settings
from .cursor import CursorPayload, decode_cursor, encode_cursor, sanitize_fts_query
from .errors import BadRequestError, ConflictError, NotFoundError, utc_now_iso
from .models import ArticleCreateRequest, ArticleStatus, ArticleUpdateRequest, SortBy, SortDir
from .security import AuthenticatedUser

_ARTICLE_COLUMNS = (
    "a.id, a.slug, a.headline_gu, a.headline_en, a.summary_gu, "
    "a.category, a.district, a.author, a.status, a.views_count, "
    "a.is_breaking, a.published_at, a.created_at, a.updated_at, a.version"
)


def _article_snapshot(row: sqlite3.Row, tags: list[str] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": int(row["id"]),
        "slug": row["slug"],
        "headline_gu": row["headline_gu"],
        "headline_en": row["headline_en"],
        "summary_gu": row["summary_gu"],
        "category": row["category"],
        "district": row["district"],
        "author": row["author"],
        "status": row["status"],
        "views_count": int(row["views_count"]),
        "is_breaking": bool(row["is_breaking"]),
        "published_at": row["published_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "version": int(row["version"]),
    }
    if "body_gu" in row.keys():
        data["body_gu"] = row["body_gu"]
    if tags is not None:
        data["tags"] = tags
    return data


class NewsRepository:
    """Data-access layer executing indexed SQL with atomic audit trail writes."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _fetch_tags_map(self, conn: sqlite3.Connection, article_ids: list[int]) -> dict[int, list[str]]:
        if not article_ids:
            return {}
        placeholders = ",".join("?" for _ in article_ids)
        rows = conn.execute(
            f"""
            SELECT at.article_id, t.slug
            FROM article_tags at
            JOIN tags t ON t.id = at.tag_id
            WHERE at.article_id IN ({placeholders})
            ORDER BY t.slug ASC
            """,
            tuple(article_ids),
        ).fetchall()
        result: dict[int, list[str]] = {}
        for row in rows:
            result.setdefault(int(row["article_id"]), []).append(row["slug"])
        return result

    def _sync_article_tags(self, conn: sqlite3.Connection, article_id: int, tag_slugs: list[str]) -> list[str]:
        normalized = sorted({t.strip().lower() for t in tag_slugs if t.strip()})
        conn.execute("DELETE FROM article_tags WHERE article_id = ?", (article_id,))
        for slug in normalized:
            conn.execute(
                "INSERT OR IGNORE INTO tags (slug, label_gu) VALUES (?, ?)",
                (slug, slug),
            )
            tag_row = conn.execute("SELECT id FROM tags WHERE slug = ?", (slug,)).fetchone()
            if tag_row is not None:
                conn.execute(
                    "INSERT OR IGNORE INTO article_tags (article_id, tag_id) VALUES (?, ?)",
                    (article_id, int(tag_row["id"])),
                )
        return normalized

    def build_search_sql(
        self,
        *,
        q: str | None = None,
        category: str | None = None,
        district: str | None = None,
        status: str | None = "published",
        tag: str | None = None,
        author: str | None = None,
        is_breaking: bool | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        min_views: int | None = None,
        sort_by: SortBy = SortBy.published_at,
        sort_dir: SortDir = SortDir.desc,
        cursor: str | None = None,
        limit: int = 20,
    ) -> tuple[str, list[Any], str, str]:
        """Compile an indexed SQL query and parameter list for search + keyset pagination."""
        effective_sort = sort_by
        if effective_sort is SortBy.relevance and not (q and q.strip()):
            raise BadRequestError(
                "Sorting by 'relevance' requires a non-empty search query parameter 'q'.",
                code="INVALID_SORT",
            )

        effective_dir = sort_dir.value
        cursor_payload: CursorPayload | None = None
        if cursor:
            cursor_payload = decode_cursor(
                cursor,
                expected_sort_by=effective_sort.value,
                expected_sort_dir=effective_dir,
                secret=self.settings.cursor_secret,
            )

        where_clauses: list[str] = []
        params: list[Any] = []
        joins: list[str] = []
        select_extra = ""

        if q and q.strip():
            fts_expr = sanitize_fts_query(q)
            joins.append("JOIN articles_fts ON articles_fts.rowid = a.id")
            where_clauses.append("articles_fts MATCH ?")
            params.append(fts_expr)
            if effective_sort is SortBy.relevance:
                select_extra = ", articles_fts.rank AS relevance_score"

        if category:
            where_clauses.append("a.category = ?")
            params.append(category)
        if district:
            where_clauses.append("a.district = ?")
            params.append(district)
        if status:
            where_clauses.append("a.status = ?")
            params.append(status)
        if is_breaking is not None:
            where_clauses.append("a.is_breaking = ?")
            params.append(1 if is_breaking else 0)
        if author:
            where_clauses.append("a.author = ?")
            params.append(author)
        if date_from:
            where_clauses.append("a.published_at >= ?")
            params.append(date_from)
        if date_to:
            where_clauses.append("a.published_at <= ?")
            params.append(date_to)
        if min_views is not None:
            where_clauses.append("a.views_count >= ?")
            params.append(min_views)
        if tag:
            joins.append("JOIN article_tags at_filter ON at_filter.article_id = a.id")
            joins.append("JOIN tags t_filter ON t_filter.id = at_filter.tag_id")
            where_clauses.append("t_filter.slug = ?")
            params.append(tag.strip().lower())

        # Exclude null published_at when sorting by publication timestamp.
        if effective_sort is SortBy.published_at and status != "draft":
            where_clauses.append("a.published_at IS NOT NULL")

        op = "<" if effective_dir == "desc" else ">"
        order_dir = "DESC" if effective_dir == "desc" else "ASC"

        if effective_sort is SortBy.published_at:
            order_sql = f"a.published_at {order_dir}, a.id {order_dir}"
        elif effective_sort is SortBy.views_count:
            order_sql = f"a.views_count {order_dir}, a.id {order_dir}"
        else:
            # SQLite FTS5 rank (BM25) is negative where lower = more relevant.
            bm25_dir = "ASC" if effective_dir == "desc" else "DESC"
            bm25_op = ">" if effective_dir == "desc" else "<"
            order_sql = f"articles_fts.rank {bm25_dir}, a.id {order_dir}"
            op = bm25_op

        if cursor_payload is not None:
            if effective_sort is SortBy.relevance:
                where_clauses.append(
                    f"(articles_fts.rank {op} ? OR (articles_fts.rank = ? AND a.id {'<' if effective_dir == 'desc' else '>'} ?))"
                )
                params.extend([cursor_payload.sort_value, cursor_payload.sort_value, cursor_payload.last_id])
            elif effective_sort is SortBy.published_at:
                # Row-value seek lets SQLite traverse the composite B-tree index with zero temp B-tree sort.
                where_clauses.append(f"(a.published_at, a.id) {op} (?, ?)")
                params.extend([cursor_payload.sort_value, cursor_payload.last_id])
            else:
                where_clauses.append(f"(a.views_count, a.id) {op} (?, ?)")
                params.extend([cursor_payload.sort_value, cursor_payload.last_id])

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        join_sql = " ".join(joins)
        sql = (
            f"SELECT {_ARTICLE_COLUMNS}{select_extra} "
            f"FROM articles a {join_sql} "
            f"{where_sql} "
            f"ORDER BY {order_sql} "
            f"LIMIT ?"
        )
        params.append(limit + 1)
        return sql, params, effective_sort.value, effective_dir

    def search_articles(
        self,
        conn: sqlite3.Connection,
        *,
        limit: int = 20,
        **kwargs: Any,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        sql, params, sort_key, sort_dir = self.build_search_sql(limit=limit, **kwargs)
        rows = conn.execute(sql, tuple(params)).fetchall()
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)

        has_more = len(rows) > limit
        page_rows = rows[:limit]
        ids = [int(r["id"]) for r in page_rows]
        tags_map = self._fetch_tags_map(conn, ids)

        items: list[dict[str, Any]] = []
        for row in page_rows:
            item = _article_snapshot(row, tags_map.get(int(row["id"]), []))
            if "relevance_score" in row.keys():
                item["relevance_score"] = round(-float(row["relevance_score"]), 4)
            items.append(item)

        next_cursor: str | None = None
        if has_more and page_rows:
            last = page_rows[-1]
            if sort_key == "published_at":
                sv = last["published_at"]
            elif sort_key == "views_count":
                sv = int(last["views_count"])
            else:
                sv = float(last["relevance_score"])
            next_cursor = encode_cursor(
                CursorPayload(sort_by=sort_key, sort_dir=sort_dir, sort_value=sv, last_id=int(last["id"])),
                self.settings.cursor_secret,
            )

        return {
            "items": items,
            "pagination": {
                "limit": limit,
                "returned": len(items),
                "has_more": has_more,
                "next_cursor": next_cursor,
                "sort_by": sort_key,
                "sort_dir": sort_dir,
            },
            "meta": {
                "query_time_ms": elapsed_ms,
            },
        }

    def get_article(self, conn: sqlite3.Connection, article_id: int) -> dict[str, Any]:
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Article with id {article_id} was not found.")
        tags = self._fetch_tags_map(conn, [article_id]).get(article_id, [])
        return _article_snapshot(row, tags)

    def create_article(
        self,
        conn: sqlite3.Connection,
        payload: ArticleCreateRequest,
        *,
        actor: AuthenticatedUser,
        request_id: str | None,
        ip_address: str | None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        published_at = now if payload.status is ArticleStatus.published else None
        conn.execute("BEGIN IMMEDIATE")
        try:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO articles (
                        slug, headline_gu, headline_en, summary_gu, body_gu,
                        category, district, author, status,
                        views_count, is_breaking, published_at,
                        created_at, updated_at, version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, 0)
                    """,
                    (
                        payload.slug,
                        payload.headline_gu,
                        payload.headline_en,
                        payload.summary_gu,
                        payload.body_gu,
                        payload.category.value,
                        payload.district.value,
                        payload.author,
                        payload.status.value,
                        1 if payload.is_breaking else 0,
                        published_at,
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"Article slug '{payload.slug}' already exists.") from exc

            article_id = int(cur.lastrowid)
            tags = self._sync_article_tags(conn, article_id, payload.tags)
            fresh = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
            assert fresh is not None
            snapshot = _article_snapshot(fresh, tags)
            write_audit_log(
                conn,
                entity_type="article",
                entity_id=article_id,
                action="CREATE",
                actor=actor,
                previous_value=None,
                new_value=snapshot,
                request_id=request_id,
                ip_address=ip_address,
            )
            conn.execute("COMMIT")
            return snapshot
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def update_article(
        self,
        conn: sqlite3.Connection,
        article_id: int,
        payload: ArticleUpdateRequest,
        *,
        actor: AuthenticatedUser,
        request_id: str | None,
        ip_address: str | None,
    ) -> dict[str, Any]:
        updates = payload.model_dump(exclude_unset=True, exclude={"expected_version", "tags"})
        if not updates and payload.tags is None:
            raise BadRequestError("No fields provided to update.")

        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Article with id {article_id} was not found.")
            prev_tags = self._fetch_tags_map(conn, [article_id]).get(article_id, [])
            previous_snapshot = _article_snapshot(row, prev_tags)

            current_version = int(row["version"])
            if payload.expected_version is not None and payload.expected_version != current_version:
                raise ConflictError(
                    "Article was modified by another user. Refresh and retry.",
                    code="VERSION_CONFLICT",
                    details={"expected_version": payload.expected_version, "current_version": current_version},
                )

            now = utc_now_iso()
            set_clauses: list[str] = ["updated_at = ?", "version = version + 1"]
            params: list[Any] = [now]

            action = "UPDATE"
            for field, val in updates.items():
                if field == "category":
                    val = val.value if hasattr(val, "value") else val
                elif field == "district":
                    val = val.value if hasattr(val, "value") else val
                elif field == "status":
                    val = val.value if hasattr(val, "value") else val
                    if val == "published" and row["status"] != "published":
                        action = "PUBLISH"
                        if row["published_at"] is None:
                            set_clauses.append("published_at = ?")
                            params.append(now)
                    elif val == "archived" and row["status"] != "archived":
                        action = "ARCHIVE"
                elif field == "is_breaking":
                    val = 1 if val else 0
                set_clauses.append(f"{field} = ?")
                params.append(val)

            params.extend([article_id, current_version])
            cur = conn.execute(
                f"UPDATE articles SET {', '.join(set_clauses)} WHERE id = ? AND version = ?",
                tuple(params),
            )
            if cur.rowcount != 1:
                raise ConflictError("Concurrent update conflict.", code="VERSION_CONFLICT")

            if payload.tags is not None:
                new_tags = self._sync_article_tags(conn, article_id, payload.tags)
            else:
                new_tags = prev_tags

            fresh = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
            assert fresh is not None
            new_snapshot = _article_snapshot(fresh, new_tags)

            write_audit_log(
                conn,
                entity_type="article",
                entity_id=article_id,
                action=action,
                actor=actor,
                previous_value=previous_snapshot,
                new_value=new_snapshot,
                request_id=request_id,
                ip_address=ip_address,
            )
            conn.execute("COMMIT")
            return new_snapshot
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def delete_article(
        self,
        conn: sqlite3.Connection,
        article_id: int,
        *,
        actor: AuthenticatedUser,
        request_id: str | None,
        ip_address: str | None,
    ) -> dict[str, Any]:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Article with id {article_id} was not found.")
            prev_tags = self._fetch_tags_map(conn, [article_id]).get(article_id, [])
            previous_snapshot = _article_snapshot(row, prev_tags)

            conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
            write_audit_log(
                conn,
                entity_type="article",
                entity_id=article_id,
                action="DELETE",
                actor=actor,
                previous_value=previous_snapshot,
                new_value=None,
                request_id=request_id,
                ip_address=ip_address,
            )
            conn.execute("COMMIT")
            return {"deleted": True, "article_id": article_id}
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def list_audit_logs(
        self,
        conn: sqlite3.Connection,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        actor_username: str | None = None,
        action: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if entity_type:
            clauses.append("entity_type = ?")
            params.append(entity_type)
        if entity_id:
            clauses.append("entity_id = ?")
            params.append(entity_id)
        if actor_username:
            clauses.append("actor_username = ?")
            params.append(actor_username)
        if action:
            clauses.append("action = ?")
            params.append(action)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        rows = conn.execute(
            f"SELECT * FROM audit_logs {where_sql} ORDER BY changed_at DESC, id DESC LIMIT ?",
            tuple(params),
        ).fetchall()
        return [row_to_audit_dict(r) for r in rows]

    def get_facets(self, conn: sqlite3.Connection) -> dict[str, Any]:
        by_category = {
            r["category"]: int(r["cnt"])
            for r in conn.execute(
                "SELECT category, COUNT(*) AS cnt FROM articles WHERE status = 'published' GROUP BY category ORDER BY cnt DESC"
            ).fetchall()
        }
        by_district = {
            r["district"]: int(r["cnt"])
            for r in conn.execute(
                "SELECT district, COUNT(*) AS cnt FROM articles WHERE status = 'published' GROUP BY district ORDER BY cnt DESC"
            ).fetchall()
        }
        total = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        return {"total_articles": total, "categories": by_category, "districts": by_district}
