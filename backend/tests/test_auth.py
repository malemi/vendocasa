"""Sessions on API requests (backend/app/auth.py), with the in-memory session store."""

from __future__ import annotations

import logging

import pytest

from app import auth
from app.auth import AuthFailure, verify_session
from app.config import settings
from app.services import accounts, disposable_domains
from app.services.accounts import Account
from tests.auth_helpers import OWNER_EMAIL, OWNER_ID, auth_headers, make_session


async def _failure(token: str) -> tuple[str, int]:
    with pytest.raises(AuthFailure) as info:
        await verify_session(token)
    return info.value.code, info.value.status_code


@pytest.mark.asyncio
async def test_a_live_session_yields_its_account():
    account = await verify_session(make_session("aaaa1111-0000-4000-8000-000000000001", "mario@example.com"))
    assert account == Account(id="aaaa1111-0000-4000-8000-000000000001", email="mario@example.com")
    assert not account.is_owner


@pytest.mark.asyncio
async def test_unknown_and_expired_sessions_are_refused():
    assert await _failure("A" * 43) == ("invalid_token", 401)
    assert await _failure(make_session(expired=True)) == ("session_expired", 401)


@pytest.mark.asyncio
@pytest.mark.parametrize("email", ["someone@mailinator.com", "someone@inbox.yopmail.com"])
async def test_a_session_of_a_disposable_address_is_refused(email):
    assert await _failure(make_session(email=email)) == ("disposable_email", 403)


@pytest.mark.asyncio
async def test_an_unavailable_session_store_refuses(monkeypatch, caplog):
    async def _broken(token):
        raise RuntimeError("connection refused for user@example.com")

    monkeypatch.setattr(accounts, "account_for_session", _broken)
    with caplog.at_level(logging.DEBUG):
        assert await _failure(make_session()) == ("auth_unavailable", 503)
    assert "user@example.com" not in caplog.text


@pytest.mark.asyncio
async def test_an_unavailable_domain_list_refuses(monkeypatch):
    async def _broken(email):
        raise RuntimeError("database down")

    monkeypatch.setattr(auth, "is_disposable", _broken)
    assert await _failure(make_session()) == ("auth_unavailable", 503)


def test_the_owner_is_the_configured_address_only(monkeypatch):
    monkeypatch.setattr(settings, "owner_email", OWNER_EMAIL)
    assert Account(id=OWNER_ID, email=OWNER_EMAIL).is_owner
    assert not Account(id=OWNER_ID, email="owner@example.com.evil.test").is_owner
    assert not Account(id=OWNER_ID, email="someone@example.com").is_owner
    monkeypatch.setattr(settings, "owner_email", "")
    assert not Account(id=OWNER_ID, email="").is_owner
    assert not Account(id=OWNER_ID, email=OWNER_EMAIL).is_owner


def test_the_owner_address_is_put_in_its_canonical_form_at_startup(monkeypatch):
    monkeypatch.setattr(settings, "owner_email", " Owner@Example.com ")
    accounts.check_configuration()
    assert settings.owner_email == OWNER_EMAIL
    for unusable in ("owner", "owner@esempiò.it", "a@example.com, b@example.com"):
        monkeypatch.setattr(settings, "owner_email", unusable)
        with pytest.raises(RuntimeError):
            accounts.check_configuration()


def test_a_link_may_not_live_less_than_the_limits_window(monkeypatch):
    monkeypatch.setattr(settings, "sign_in_link_minutes", 59)
    with pytest.raises(RuntimeError):
        accounts.check_configuration()


def test_signing_out_ends_the_session_on_the_server(client):
    headers = auth_headers("aaaa1111-0000-4000-8000-000000000001")
    assert client.post("/api/auth/sign-out", headers=headers).status_code == 204
    replayed = client.post("/api/auth/sign-out", headers=headers)
    assert replayed.status_code == 401
    assert replayed.json()["detail"]["error"] == "invalid_token"


def test_other_calls_never_keep_a_session_from_being_ended(client, monkeypatch):
    monkeypatch.setattr(settings, "route_requests_per_minute", 2)
    account = "aaaa1111-0000-4000-8000-000000000001"
    headers = auth_headers(account)
    statuses = [client.get("/api/coefficients", headers=headers).status_code for _ in range(4)]
    assert statuses == [200, 200, 429, 429]
    assert client.post("/api/auth/sign-out", headers=headers).status_code == 204
    assert client.get("/api/coefficients", headers=headers).status_code == 401


def test_sign_outs_have_a_limit_of_their_own(client, monkeypatch):
    monkeypatch.setattr(settings, "route_requests_per_minute", 2)
    account = "aaaa1111-0000-4000-8000-000000000001"
    statuses = [client.post("/api/auth/sign-out", headers=auth_headers(account)).status_code for _ in range(3)]
    assert statuses == [204, 204, 429]
    other = "bbbb2222-0000-4000-8000-000000000002"
    assert client.post("/api/auth/sign-out", headers=auth_headers(other)).status_code == 204


def test_domain_candidates_cover_parent_domains():
    assert disposable_domains.email_domain_candidates("a@Mail.Tempmail.Example.") == [
        "mail.tempmail.example",
        "tempmail.example",
        "example",
    ]
