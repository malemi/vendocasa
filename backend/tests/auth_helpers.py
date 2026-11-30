"""Sessions for unit tests, held in memory instead of the database.

`conftest.py` points `accounts.account_for_session` and `accounts.end_session`
at this store. The real store is tested on PostgreSQL in
`tests/integration/test_accounts.py`.
"""

from __future__ import annotations

import secrets
import uuid

from app.services.accounts import Account, SignInRefused

OWNER_ID = "00000000-0000-4000-8000-00000000000a"
OWNER_EMAIL = "owner@example.com"

_sessions: dict[str, Account | None] = {}  # None: the session has expired


def reset_sessions() -> None:
    _sessions.clear()


def make_session(account_id: str | None = None, email: str | None = None, *, expired: bool = False) -> str:
    """A session token for an account. The owner's ID gets the owner's address."""
    account_id = account_id or str(uuid.uuid4())
    if email is None:
        email = OWNER_EMAIL if account_id == OWNER_ID else f"user-{account_id[:8]}@example.com"
    token = secrets.token_urlsafe(32)
    _sessions[token] = None if expired else Account(id=account_id, email=email)
    return token


def auth_headers(account_id: str | None = None, email: str | None = None, *,
                 expired: bool = False) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_session(account_id, email, expired=expired)}"}


async def account_for_session(token: str) -> Account:
    if token not in _sessions:
        raise SignInRefused("invalid_token")
    account = _sessions[token]
    if account is None:
        raise SignInRefused("session_expired")
    return account


async def end_session(token: str) -> None:
    _sessions.pop(token, None)
