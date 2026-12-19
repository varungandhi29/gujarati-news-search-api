"""Shared fixtures for the Samachar Gujarat Search API test suite."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from news_api.app import create_app
from news_api.config import Settings
from news_api.seed import seed_database


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=str(tmp_path / "test_news.db"),
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long",
        cursor_secret="test-cursor-secret-key-at-least-32-bytes",
    )


@pytest.fixture
def seeded_app(test_settings: Settings):
    seed_database(count=250, batch_size=250, settings=test_settings, seed=99)
    return create_app(test_settings)


@pytest.fixture
def client(seeded_app) -> TestClient:
    return TestClient(seeded_app)


def login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
