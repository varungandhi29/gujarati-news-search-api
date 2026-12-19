"""Tests for Gujarati FTS5 search, filters, sorting, and stable cursor pagination."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import login_headers


def test_gujarati_full_text_search_and_bm25_relevance(client: TestClient) -> None:
    headers = login_headers(client, "reader", "Reader@2026")
    resp = client.get(
        "/api/v1/articles/search",
        params={"q": "અમદાવાદ", "sort_by": "relevance", "limit": 10},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["pagination"]["returned"] >= 1
    assert "query_time_ms" in body["meta"]
    for item in body["items"]:
        assert "relevance_score" in item


def test_stable_cursor_pagination_has_no_duplicates_or_skips_during_inserts(client: TestClient) -> None:
    reader_headers = login_headers(client, "reader", "Reader@2026")
    editor_headers = login_headers(client, "editor", "Editor@2026")

    seen_ids: list[int] = []
    cursor = None
    page_num = 0
    while True:
        params = {"category": "politics", "sort_by": "published_at", "sort_dir": "desc", "limit": 7}
        if cursor:
            params["cursor"] = cursor
        resp = client.get("/api/v1/articles/search", params=params, headers=reader_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        page_ids = [item["id"] for item in data["items"]]
        seen_ids.extend(page_ids)

        # Insert a brand-new breaking article mid-pagination (newer published_at than page 1).
        if page_num == 0:
            create_resp = client.post(
                "/api/v1/articles",
                headers=editor_headers,
                json={
                    "slug": "mid-pagination-breaking-politics-2026",
                    "headline_gu": "ચાલુ પેજિનેશન દરમિયાન નવો તાજો રાજકીય અહેવાલ",
                    "headline_en": "New breaking politics report inserted mid-pagination",
                    "summary_gu": "કર્સર પેજિનેશન સ્થિર રહે તેની ખાતરી કરવા માટે નવો અહેવાલ.",
                    "body_gu": "ગાંધીનગર: નવો બ્રેકિંગ અહેવાલ ઉમેરવા છતાં પાછલા પેજમાં કોઈ ડુપ્લિકેટ કે ચૂકી ગયેલ આઈટમ નથી.",
                    "category": "politics",
                    "district": "gandhinagar",
                    "author": "મેઘા શાહ",
                    "status": "published",
                    "is_breaking": True,
                    "tags": ["breaking"],
                },
            )
            assert create_resp.status_code == 201
            newly_inserted_id = create_resp.json()["id"]

        cursor = data["pagination"]["next_cursor"]
        page_num += 1
        if not data["pagination"]["has_more"]:
            break

    # No duplicate IDs anywhere across pages, and the newly inserted newer item never broke cursor stability.
    assert len(seen_ids) == len(set(seen_ids))
    assert newly_inserted_id not in seen_ids


def test_tampered_or_mismatched_cursor_returns_consistent_400_error(client: TestClient) -> None:
    headers = login_headers(client, "reader", "Reader@2026")
    resp = client.get("/api/v1/articles/search", params={"limit": 5}, headers=headers)
    valid_cursor = resp.json()["pagination"]["next_cursor"]
    assert valid_cursor

    tampered = client.get(
        "/api/v1/articles/search",
        params={"cursor": valid_cursor + "x"},
        headers=headers,
    )
    assert tampered.status_code == 400
    assert tampered.json()["error"]["code"] == "INVALID_CURSOR"
    assert tampered.json()["error"]["request_id"].startswith("req_")

    mismatched = client.get(
        "/api/v1/articles/search",
        params={"sort_by": "views_count", "cursor": valid_cursor},
        headers=headers,
    )
    assert mismatched.status_code == 400
    assert mismatched.json()["error"]["code"] == "INVALID_CURSOR"


def test_relevance_sort_without_query_and_validation_errors(client: TestClient) -> None:
    headers = login_headers(client, "reader", "Reader@2026")
    r1 = client.get("/api/v1/articles/search", params={"sort_by": "relevance"}, headers=headers)
    assert r1.status_code == 400
    assert r1.json()["error"]["code"] == "INVALID_SORT"

    r2 = client.get("/api/v1/articles/search", params={"limit": 500}, headers=headers)
    assert r2.status_code == 422
    assert r2.json()["error"]["code"] == "VALIDATION_ERROR"
    assert isinstance(r2.json()["error"]["details"], list)
