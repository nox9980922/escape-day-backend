from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fakes import FakeMaps, FakePtt, FakeStore, fake_verify  # noqa: E402
from plan_utils.clock import TW  # noqa: E402
from server import create_app  # noqa: E402
from settings import Settings  # noqa: E402

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=TW)


@pytest.fixture
def config():
    return Settings(
        database_url="postgresql://unused",
        google_client_id="test-client.apps.googleusercontent.com",
        allowed_origins=("http://localhost:5173",),
        allowed_emails=frozenset({"alice@example.com", "bob@example.com"}),
        job_token="job-secret-for-tests",
        maps_server_key="test-key",
        daily_google_calls_per_user=100,
        login_rate_per_minute=10,
    )


@pytest.fixture
def store():
    return FakeStore(now=lambda: NOW)


@pytest.fixture
def maps():
    return FakeMaps()


@pytest.fixture
def ptt():
    return FakePtt()


@pytest.fixture
def app(config, store, maps, ptt):
    return create_app(config, store=store, maps=maps, ptt=ptt, verify_token=fake_verify, now=lambda: NOW)


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, email="alice@example.com") -> dict:
    response = client.post("/auth/login", json={"credential": f"ok|{email}|sub-{email}"})
    assert response.status_code == 200, response.get_json()
    return {"Authorization": f"Bearer {response.get_json()['token']}"}


@pytest.fixture
def auth(client):
    return login(client)
