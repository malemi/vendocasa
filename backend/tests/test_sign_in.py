"""The sign-in routes (backend/app/api/auth.py) and their limits per client address.

The account store and the mailer are replaced here; both have their own tests:
`tests/integration/test_accounts.py` on PostgreSQL and `tests/test_mailer.py`.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from app.api import auth as sign_in
from app.config import settings
from app.refusals import REFUSAL_MESSAGES
from app.services import accounts, mailer
from app.services.accounts import Account, LinkLimited, NewSession, SignInRefused, normalize_email

ADDRESS = "mario@example.com"
TOKEN = "t" * 43


@pytest.fixture
def stubs(monkeypatch):
    """Record what the routes ask of the store and the mailer."""
    calls = SimpleNamespace(links=[], mails=[], used=[], discarded=[])

    async def create_link(email):
        calls.links.append(email)
        return TOKEN

    async def send(recipient, token):
        calls.mails.append((recipient, token))

    real_use_link = accounts.use_link

    async def use_link(token):
        if not accounts._well_formed(token):
            return await real_use_link(token)  # refused before any query
        calls.used.append(token)
        return NewSession("s" * 43, Account(id="id-1", email=ADDRESS))

    async def discard_link(token):
        calls.discarded.append(token)

    monkeypatch.setattr(accounts, "create_link", create_link)
    monkeypatch.setattr(accounts, "use_link", use_link)
    monkeypatch.setattr(accounts, "discard_link", discard_link)
    monkeypatch.setattr(mailer, "send_sign_in_link", send)
    monkeypatch.setattr(settings, "public_url", "https://vendocasa.example")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_sender", "noreply@example.com")
    return calls


def _refused(response, status, code):
    assert response.status_code == status
    assert response.json()["detail"] == {"error": code, "message": REFUSAL_MESSAGES[code]}


def test_a_request_sends_one_link_to_the_normalized_address(client, stubs):
    response = client.post("/api/auth/link", json={"email": "  Mario@Example.COM "})
    assert (response.status_code, response.json()) == (202, {"status": "sent"})
    assert stubs.links == [ADDRESS]
    assert stubs.mails == [(ADDRESS, TOKEN)]
    assert TOKEN not in response.text


@pytest.mark.parametrize("value", [
    "", "mario", "mario@", "@example.com", "mario@example", "mario@@example.com", "mario rossi@example.com",
    "mario@example.com\nBcc: altro@example.com", "mario@example.com, altro@example.com", "<mario@example.com>",
    '"mario"@example.com', "mario@exa_mple.com", "mario@-example.com", "mario@example..com",
    "mario@esempiò.it", "Kate@example.com", "m" * 65 + "@example.com", "m@" + "a" * 250 + ".com",
    "\u00a0mario@example.com", "mario@example.com\u3000",
    # RFC 2047 encoded words, which a mail header would decode
    "=?utf-8?q?victim=40gmail=2ecom=2ca?=@attacker.example", "=?utf-8?q??=@example.com",
    "=?utf-8?q?=0abcc?=@example.com",
    "mario@example.com.", "mario@[192.0.2.1]", "Mario <mario@example.com>", "mario@example.com;luisa@example.com",
])
def test_an_unusable_address_is_refused_and_sends_nothing(client, stubs, value):
    _refused(client.post("/api/auth/link", json={"email": value}), 400, "invalid_email")
    assert stubs.links == stubs.mails == []


@pytest.mark.parametrize("value", ["mario+casa@example.com", "m.rossi@mail.example.co.it", "o'neill@example.com"])
def test_ordinary_addresses_are_accepted(value):
    assert normalize_email(value) == value


@pytest.mark.parametrize("email", ["x@mailinator.com", "x@inbox.yopmail.com"])
def test_a_disposable_address_is_refused_and_sends_nothing(client, stubs, email):
    _refused(client.post("/api/auth/link", json={"email": email}), 403, "disposable_email")
    assert stubs.links == stubs.mails == []


def test_an_unavailable_domain_list_refuses_and_sends_nothing(client, stubs, monkeypatch):
    async def _broken(email):
        raise RuntimeError("database down")

    monkeypatch.setattr(sign_in, "is_disposable", _broken)
    _refused(client.post("/api/auth/link", json={"email": ADDRESS}), 503, "auth_unavailable")
    assert stubs.links == stubs.mails == []


def test_the_store_limits_reach_the_user_with_the_wait(client, stubs, monkeypatch):
    async def _limited(email):
        raise LinkLimited(42)

    monkeypatch.setattr(accounts, "create_link", _limited)
    response = client.post("/api/auth/link", json={"email": ADDRESS})
    _refused(response, 429, "sign_in_limited")
    assert response.headers["Retry-After"] == "42"
    assert stubs.mails == []


def test_an_unavailable_store_refuses_and_sends_nothing(client, stubs, monkeypatch):
    async def _broken(email):
        raise RuntimeError("database down")

    monkeypatch.setattr(accounts, "create_link", _broken)
    _refused(client.post("/api/auth/link", json={"email": ADDRESS}), 503, "auth_unavailable")
    assert stubs.mails == []


@pytest.mark.parametrize("missing", ["public_url", "smtp_host", "smtp_sender"])
def test_without_mail_configuration_nobody_can_ask_for_a_link(client, stubs, monkeypatch, missing):
    monkeypatch.setattr(settings, missing, "")
    _refused(client.post("/api/auth/link", json={"email": ADDRESS}), 503, "auth_unavailable")
    assert stubs.links == stubs.mails == []


@pytest.mark.parametrize("certain", [True, False])
def test_a_failed_delivery_is_reported_in_italian(client, stubs, monkeypatch, certain):
    """A link that certainly did not leave is discarded; one that may arrive keeps working."""
    async def _failed(recipient, token):
        raise mailer.DeliveryFailed("SMTPServerDisconnected", certain=certain)

    monkeypatch.setattr(mailer, "send_sign_in_link", _failed)
    _refused(client.post("/api/auth/link", json={"email": ADDRESS}), 503, "sign_in_email_failed")
    assert stubs.discarded == ([TOKEN] if certain else [])


@pytest.mark.parametrize("headers", [
    {"Host": "evil.example"}, {"X-Forwarded-Host": "evil.example"}, {"Forwarded": "host=evil.example"},
    {"Origin": "https://evil.example"}, {"Referer": "https://evil.example/"},
])
def test_the_links_origin_comes_from_configuration_only(client, stubs, headers):
    body = {"email": ADDRESS, "redirect_to": "https://evil.example"}
    client.post("/api/auth/link?origin=https://evil.example", json=body, headers=headers)
    assert [mailer.sign_in_url(token) for _recipient, token in stubs.mails] == [
        f"https://vendocasa.example/#accesso={TOKEN}"]


def test_link_requests_are_limited_per_client_address_whatever_header_it_writes(client, stubs, monkeypatch):
    monkeypatch.setattr(settings, "sign_in_requests_per_ip_per_hour", 2)
    for i in range(2):
        ok = client.post("/api/auth/link", json={"email": f"a{i}@example.com"},
                         headers={"X-Forwarded-For": f"198.51.100.{i}, 192.0.2.7"})
        assert ok.status_code == 202
    refused = client.post("/api/auth/link", json={"email": "a2@example.com"},
                          headers={"X-Forwarded-For": "198.51.100.99, 192.0.2.7"})
    _refused(refused, 429, "sign_in_limited")
    assert int(refused.headers["Retry-After"]) > 0
    other = client.post("/api/auth/link", json={"email": "a3@example.com"},
                        headers={"X-Forwarded-For": "198.51.100.99, 192.0.2.8"})
    assert other.status_code == 202
    assert len(stubs.mails) == 3


def test_an_unusable_address_does_not_use_up_the_client_limit(client, stubs, monkeypatch):
    monkeypatch.setattr(settings, "sign_in_requests_per_ip_per_hour", 1)
    for _ in range(3):
        _refused(client.post("/api/auth/link", json={"email": "mario"}), 400, "invalid_email")
    assert client.post("/api/auth/link", json={"email": ADDRESS}).status_code == 202


def test_values_that_are_too_long_get_the_italian_refusals(client, stubs):
    _refused(client.post("/api/auth/link", json={"email": "m" * 3_000 + "@example.com"}), 400, "invalid_email")
    _refused(client.post("/api/auth/verify", json={"token": "t" * 3_000}), 400, "invalid_link")


def test_a_link_is_exchanged_for_a_session(client, stubs):
    response = client.post("/api/auth/verify", json={"token": TOKEN})
    assert response.status_code == 200
    assert response.json() == {"token": "s" * 43, "account": {"id": "id-1", "email": ADDRESS}}
    assert stubs.used == [TOKEN]


@pytest.mark.parametrize(("code", "status"), [("invalid_link", 400), ("disposable_email", 403)])
def test_a_refused_link_says_why_in_italian(client, stubs, monkeypatch, code, status):
    async def _refuse(token):
        raise SignInRefused(code)

    monkeypatch.setattr(accounts, "use_link", _refuse)
    _refused(client.post("/api/auth/verify", json={"token": TOKEN}), status, code)


def test_verifications_are_limited_per_client_address(client, stubs, monkeypatch):
    monkeypatch.setattr(settings, "sign_in_attempts_per_ip", 3)
    headers = {"X-Forwarded-For": "192.0.2.7"}
    statuses = [client.post("/api/auth/verify", json={"token": TOKEN}, headers=headers).status_code for _ in range(4)]
    assert statuses == [200, 200, 200, 429]
    other = client.post("/api/auth/verify", json={"token": TOKEN}, headers={"X-Forwarded-For": "192.0.2.8"})
    assert other.status_code == 200
    assert len(stubs.used) == 4


def test_sign_in_bodies_are_bounded(client, stubs):
    for path in ("/api/auth/link", "/api/auth/verify"):
        response = client.post(path, content=b'{"email": "' + b"a" * 5000 + b'"}',
                               headers={"Content-Type": "application/json"})
        assert response.status_code == 413, path


FIELDS = {"/api/auth/link": "email", "/api/auth/verify": "token"}


@pytest.mark.parametrize("path", sorted(FIELDS))
@pytest.mark.parametrize("value", [
    '"SECRET' + "u" * 400 + '\\udc00"',       # too long, with a lone surrogate
    "[" * 1_900 + '"SECRET"' + "]" * 1_900,     # too deep to be written back
    "NaN", '{"SECRET": 1}', '["SECRET"]', "SECRET", "",
], ids=["surrogate", "deep", "nan", "object", "list", "not-json", "nothing"])
def test_a_malformed_body_is_refused_without_being_echoed_or_logged(client, stubs, caplog, path, value):
    body = f'{{"{FIELDS[path]}": {value}, "other": "SECRET"}}'
    with caplog.at_level(logging.DEBUG):  # the client raises whatever the route does not handle
        response = client.post(path, content=body.encode(), headers={"Content-Type": "application/json"})
    assert response.status_code in (400, 422)
    assert "SECRET" not in response.text and "SECRET" not in caplog.text
    assert stubs.links == stubs.mails == stubs.used == []


def test_logs_carry_no_address_and_no_token(client, stubs, monkeypatch, caplog):
    async def _failed(recipient, token):
        raise mailer.DeliveryFailed("SMTPRecipientsRefused", certain=True)

    with caplog.at_level(logging.DEBUG):
        client.post("/api/auth/link", json={"email": ADDRESS})
        client.post("/api/auth/verify", json={"token": TOKEN})
        monkeypatch.setattr(mailer, "send_sign_in_link", _failed)
        client.post("/api/auth/link", json={"email": "altro@example.com"})
    for secret in (ADDRESS, "altro@example.com", TOKEN, "s" * 43):
        assert secret not in caplog.text
