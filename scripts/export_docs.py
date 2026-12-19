"""Export OpenAPI specification and a ready-to-import Postman collection."""

from __future__ import annotations

import json
from pathlib import Path

from news_api.app import app
from news_api.config import PROJECT_ROOT


def build_postman_collection() -> dict:
    base = "{{base_url}}"
    auth_header = [{"key": "Authorization", "value": "Bearer {{token}}"}]
    json_header = [{"key": "Content-Type", "value": "application/json"}]

    return {
        "info": {
            "name": "Samachar Gujarat — High-Volume Search API",
            "description": "Collection covering auth, Gujarati FTS5 search, cursor pagination, article CRUD, and immutable audit logs.",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": [
            {"key": "base_url", "value": "http://127.0.0.1:8000"},
            {"key": "token", "value": ""},
            {"key": "cursor", "value": ""},
            {"key": "article_id", "value": "1"},
        ],
        "item": [
            {
                "name": "System",
                "item": [
                    {
                        "name": "Health Check",
                        "request": {"method": "GET", "url": f"{base}/health"},
                    },
                    {
                        "name": "Facets (Categories & Districts)",
                        "request": {"method": "GET", "header": auth_header, "url": f"{base}/api/v1/facets"},
                    },
                ],
            },
            {
                "name": "Auth",
                "item": [
                    {
                        "name": "Login (Admin)",
                        "event": [
                            {
                                "listen": "test",
                                "script": {
                                    "exec": [
                                        "const json = pm.response.json();",
                                        "if (json.access_token) pm.collectionVariables.set('token', json.access_token);",
                                    ]
                                },
                            }
                        ],
                        "request": {
                            "method": "POST",
                            "header": json_header,
                            "body": {
                                "mode": "raw",
                                "raw": json.dumps({"username": "admin", "password": "Admin@2026"}, indent=2),
                            },
                            "url": f"{base}/api/v1/auth/login",
                        },
                    },
                    {
                        "name": "Current User (/me)",
                        "request": {"method": "GET", "header": auth_header, "url": f"{base}/api/v1/auth/me"},
                    },
                ],
            },
            {
                "name": "Articles & Search",
                "item": [
                    {
                        "name": "Search Gujarati FTS5 (BM25 Relevance)",
                        "request": {
                            "method": "GET",
                            "header": auth_header,
                            "url": f"{base}/api/v1/articles/search?q=અમદાવાદ&category=sports&sort_by=relevance&limit=10",
                        },
                    },
                    {
                        "name": "Filtered Feed + Cursor Page 1",
                        "request": {
                            "method": "GET",
                            "header": auth_header,
                            "url": f"{base}/api/v1/articles/search?category=business&district=surat&sort_by=published_at&limit=20",
                        },
                    },
                    {
                        "name": "Cursor Page 2",
                        "request": {
                            "method": "GET",
                            "header": auth_header,
                            "url": f"{base}/api/v1/articles/search?category=business&district=surat&sort_by=published_at&limit=20&cursor={{{{cursor}}}}",
                        },
                    },
                    {
                        "name": "Get Article by ID",
                        "request": {"method": "GET", "header": auth_header, "url": f"{base}/api/v1/articles/{{{{article_id}}}}"},
                    },
                    {
                        "name": "Create Article (Audited)",
                        "request": {
                            "method": "POST",
                            "header": auth_header + json_header,
                            "body": {
                                "mode": "raw",
                                "raw": json.dumps(
                                    {
                                        "slug": "ahmedabad-metro-new-line-2026",
                                        "headline_gu": "અમદાવાદ મેટ્રોના નવા રૂટનું સફળ પરીક્ષણ",
                                        "headline_en": "Successful trial run of new Ahmedabad metro route",
                                        "summary_gu": "શહેરી મુસાફરો માટે ઝડપી અને સુરક્ષિત પરિવહન સુવિધા ટૂંક સમયમાં શરૂ થશે.",
                                        "body_gu": "અમદાવાદ: મેટ્રો રેલ કોર્પોરેશન દ્વારા નવા વિભાગનું સફળ પરીક્ષણ પૂર્ણ કરવામાં આવ્યું છે.",
                                        "category": "politics",
                                        "district": "ahmedabad",
                                        "author": "રાજેશ પટેલ",
                                        "status": "draft",
                                        "is_breaking": False,
                                        "tags": ["gujarat", "infrastructure"],
                                    },
                                    ensure_ascii=False,
                                    indent=2,
                                ),
                            },
                            "url": f"{base}/api/v1/articles",
                        },
                    },
                    {
                        "name": "Update & Publish Article (Audited)",
                        "request": {
                            "method": "PATCH",
                            "header": auth_header + json_header,
                            "body": {
                                "mode": "raw",
                                "raw": json.dumps({"status": "published", "is_breaking": True}, indent=2),
                            },
                            "url": f"{base}/api/v1/articles/{{{{article_id}}}}",
                        },
                    },
                ],
            },
            {
                "name": "Audit Logs",
                "item": [
                    {
                        "name": "Article Audit History",
                        "request": {
                            "method": "GET",
                            "header": auth_header,
                            "url": f"{base}/api/v1/articles/{{{{article_id}}}}/audit-history",
                        },
                    },
                    {
                        "name": "System Audit Logs (Admin)",
                        "request": {
                            "method": "GET",
                            "header": auth_header,
                            "url": f"{base}/api/v1/audit-logs?limit=50",
                        },
                    },
                ],
            },
        ],
    }


def main() -> None:
    out_dir = Path(PROJECT_ROOT) / "docs"
    out_dir.mkdir(parents=True, exist_ok=True)
    openapi_path = out_dir / "openapi.json"
    openapi_path.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False), encoding="utf-8")
    postman_path = out_dir / "postman_collection.json"
    postman_path.write_text(
        json.dumps(build_postman_collection(), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Exported {openapi_path} and {postman_path}")


if __name__ == "__main__":
    main()
