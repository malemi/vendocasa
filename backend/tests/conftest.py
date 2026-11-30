"""Shared pytest fixtures.

Sets a dummy ANTHROPIC_API_KEY before anything imports app.config, since
Settings() is instantiated at module-import time and app.main now raises
at import time if the key is missing (see app/main.py).
"""

from __future__ import annotations

import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-for-pytest")
os.environ.setdefault("OWNER_EMAIL", "owner@example.com")
# The application's own engine must reach nothing: its periodic jobs run in every
# test that opens the app, and would work on a developer's database. The tests in
# integration/ use TEST_DATABASE_URL explicitly.
os.environ["DATABASE_URL"] = "postgresql+psycopg://nobody:nobody@127.0.0.1:1/none"

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.services import disposable_domains
from app.services.rate_limit import rate_limiter
from app.services import accounts, spending
from tests import auth_helpers
from tests.fakes import FakeLedger, FakeResponse, make_fake_anthropic_factory

TEST_DISPOSABLE_DOMAINS = {"mailinator.com", "yopmail.com"}


@pytest.fixture(autouse=True)
def _disposable_domains():
    """Tests use a fixed domain set instead of the database table."""
    disposable_domains.set_domains_for_tests(TEST_DISPOSABLE_DOMAINS)
    yield
    disposable_domains.set_domains_for_tests(TEST_DISPOSABLE_DOMAINS)


@pytest.fixture(autouse=True)
def _sessions(request, monkeypatch):
    """Unit tests keep sessions in memory; the tests in integration/ use the real store."""
    if "integration" in request.node.path.parts and request.node.path.name == "test_accounts.py":
        yield
        return
    monkeypatch.setattr(accounts, "account_for_session", auth_helpers.account_for_session)
    monkeypatch.setattr(accounts, "end_session", auth_helpers.end_session)
    yield
    auth_helpers.reset_sessions()


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Every test starts with a clean rate-limit store.

    The limiter is a process-wide singleton (backend/app/services/rate_limit.py),
    so without this, state from one test would leak into the next.
    """
    rate_limiter._store._windows.clear()
    yield
    rate_limiter._store._windows.clear()


@pytest.fixture
def client():
    """A TestClient with the DB dependency stubbed out.

    None of the behavior under test (rate limiting, request validation, the
    tool-calling loop cap) touches the database, so the dependency is
    overridden rather than requiring a real Postgres instance in CI.
    """

    async def _fake_get_db():
        yield None

    app.dependency_overrides[get_db] = _fake_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def fake_anthropic(monkeypatch):
    """Replace AsyncAnthropic in agent.py with a no-network fake.

    Defaults to a single response that ends the turn immediately (no tool
    calls). Tests that need multi-round behavior can call
    `fake_anthropic(responses=[...])` before making a request.
    """

    def _install(responses=None):
        factory = make_fake_anthropic_factory(responses or [FakeResponse(content=[])])
        monkeypatch.setattr("app.services.agent.AsyncAnthropic", factory)
        return factory

    return _install


@pytest.fixture(autouse=True)
def ledger(monkeypatch):
    """Unit tests use an in-memory ledger with the default caps ($1 and $100)."""
    fake = FakeLedger()
    monkeypatch.setattr(spending, "reserve", fake.reserve)
    monkeypatch.setattr(spending, "settle", fake.settle)
    monkeypatch.setattr(spending, "precheck", fake.precheck)
    from app.api import chat

    chat._active_streams.clear()
    yield fake
    chat._active_streams.clear()
