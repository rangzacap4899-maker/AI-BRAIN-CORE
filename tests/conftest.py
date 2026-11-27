"""Test bootstrap: isolate the database before importing the application."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TMP_DIR = Path(tempfile.mkdtemp(prefix="abc-tests-"))
os.environ["ABC_DATA_DIR"] = str(TMP_DIR)
os.environ["ABC_DB"] = str(TMP_DIR / "test.db")
os.environ["ABC_SEED_DEMO"] = "0"

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        test_client.admin_token = app.state.admin_token
        yield test_client


@pytest.fixture(scope="session")
def admin_headers(client):
    return {"Authorization": f"Bearer {client.admin_token}"}


@pytest.fixture()
def project(client, admin_headers):
    response = client.post(
        "/api/projects",
        headers=admin_headers,
        json={"name": f"TEST PROJECT {os.urandom(3).hex()}", "description": "pytest fixture"},
    )
    assert response.status_code == 201, response.text
    return response.json()
