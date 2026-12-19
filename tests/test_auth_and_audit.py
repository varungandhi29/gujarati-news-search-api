"""Tests for JWT auth, RBAC, optimistic versioning, and immutable state-change audit logs."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import login_headers


def test_auth_required_and_consistent_error_envelope(client: TestClient) -> None:
    unauth = client.get("/api/v1/articles/search")
    assert unauth.status_code == 401
    err = unauth.json()["error"]
    assert err["code"] == "MISSING_TOKEN"
    assert "request_id" in err and "timestamp" in err

    bad_login = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_rbac_prevents_reader_mutations_and_editor_deletes(client: TestClient) -> None:
    reader = login_headers(client, "reader", "Reader@2026")
    editor = login_headers(client, "editor", "Editor@2026")

    r_create = client.post(
        "/api/v1/articles",
        headers=reader,
        json={
            "slug": "reader-forbidden-test",
            "headline_gu": "વાચકને લેખ બનાવવાની પરવાનગી નથી",
            "headline_en": "Reader cannot create articles",
            "summary_gu": "આ વિનંતી 403 ફોરબિડન ભૂલ આપવી જોઈએ.",
            "body_gu": "અમદાવાદ: ભૂમિકા આધારિત એક્સેસ કંટ્રોલ દ્વારા વાચક ખાતાઓને ફેરફાર કરતા અટકાવવામાં આવે છે.",
            "category": "culture",
            "district": "ahmedabad",
            "author": "કિરણ જોશી",
        },
    )
    assert r_create.status_code == 403
    assert r_create.json()["error"]["code"] == "FORBIDDEN"

    e_delete = client.delete("/api/v1/articles/1", headers=editor)
    assert e_delete.status_code == 403
    assert e_delete.json()["error"]["code"] == "FORBIDDEN"

    e_audit_all = client.get("/api/v1/audit-logs", headers=editor)
    assert e_audit_all.status_code == 403


def test_every_state_change_is_audited_with_actor_timestamp_and_previous_value(client: TestClient) -> None:
    editor = login_headers(client, "editor", "Editor@2026")
    admin = login_headers(client, "admin", "Admin@2026")

    # 1. CREATE (draft)
    created_resp = client.post(
        "/api/v1/articles",
        headers=editor,
        json={
            "slug": "surat-solar-park-milestone-2026",
            "headline_gu": "સુરતમાં નવો સૌર ઊર્જા પાર્ક શરૂ",
            "headline_en": "New solar energy park launched in Surat",
            "summary_gu": "હરિયાળી ઊર્જા ક્ષેત્રે દક્ષિણ ગુજરાતની મોટી સિદ્ધિ.",
            "body_gu": "સુરત: રાજ્યના સૌથી મોટા શહેરી સૌર ઊર્જા પાર્કનું ઉદ્ઘાટન કરવામાં આવ્યું છે.",
            "category": "business",
            "district": "surat",
            "author": "મેઘા શાહ",
            "status": "draft",
            "is_breaking": False,
            "tags": ["solar", "gujarat"],
        },
    )
    assert created_resp.status_code == 201
    article_id = created_resp.json()["id"]

    # 2. PUBLISH (UPDATE state transition from draft -> published)
    pub_resp = client.patch(
        f"/api/v1/articles/{article_id}",
        headers=editor,
        json={"status": "published", "is_breaking": True, "expected_version": 0},
    )
    assert pub_resp.status_code == 200
    assert pub_resp.json()["status"] == "published"
    assert pub_resp.json()["version"] == 1

    # Optimistic version conflict rejects stale edit
    stale_resp = client.patch(
        f"/api/v1/articles/{article_id}",
        headers=editor,
        json={"headline_en": "Should fail with conflict", "expected_version": 0},
    )
    assert stale_resp.status_code == 409
    assert stale_resp.json()["error"]["code"] == "VERSION_CONFLICT"

    # 3. DELETE (admin)
    del_resp = client.delete(f"/api/v1/articles/{article_id}", headers=admin)
    assert del_resp.status_code == 200

    # Verify full audit history records WHO, WHEN, and PREVIOUS VALUE for every step
    hist_resp = client.get(f"/api/v1/articles/{article_id}/audit-history", headers=admin)
    assert hist_resp.status_code == 200
    events = hist_resp.json()["items"]
    assert [e["action"] for e in events] == ["DELETE", "PUBLISH", "CREATE"]

    delete_ev, publish_ev, create_ev = events
    assert create_ev["actor"]["username"] == "editor"
    assert create_ev["previous_value"] is None
    assert create_ev["new_value"]["status"] == "draft"

    assert publish_ev["actor"]["username"] == "editor"
    assert publish_ev["previous_value"]["status"] == "draft"
    assert publish_ev["previous_value"]["is_breaking"] is False
    assert publish_ev["new_value"]["status"] == "published"
    assert publish_ev["new_value"]["is_breaking"] is True
    assert "status" in publish_ev["changed_fields"]
    assert publish_ev["changed_at"]

    assert delete_ev["actor"]["username"] == "admin"
    assert delete_ev["previous_value"]["status"] == "published"
    assert delete_ev["new_value"] is None
