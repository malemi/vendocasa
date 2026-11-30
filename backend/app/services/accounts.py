"""Accounts, emailed sign-in links and sessions, in schema `app`.

A person signs in with a link emailed to their address; there are no
passwords. `create_link` records a link before its email is sent. `use_link`
exchanges it, once, for a session, and creates the account when the address
has none: nothing exists for an address nobody confirmed. A session is renewed
while it is used, and has an absolute end.

Every function takes the address in the one form `normalize_email` gives it.
Link and session tokens are 256-bit random values. Only their SHA-256 hashes
are stored, so neither the database nor a dump of it holds a usable
credential. Each operation is one transaction, and times come from the
database's clock.
"""

from __future__ import annotations

import hashlib
import math
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.config import settings
from app.services.disposable_domains import disposable_domains, is_listed

TOKEN_BYTES = 32
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")  # secrets.token_urlsafe(TOKEN_BYTES)

# The rule browsers apply to <input type="email"> (WHATWG HTML), plus at least
# one dot in the domain. No character it allows can end a mail header, start
# another one or add a recipient. The sequence "=?" is refused as well: it
# starts an RFC 2047 encoded word, which a mail header decodes into other
# characters, commas and line breaks included.
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_EMAIL = re.compile(rf"[a-z0-9.!#$%&'*+/=?^_`{{|}}~-]{{1,64}}@{_LABEL}(?:\.{_LABEL})+")
MAX_EMAIL_LENGTH = 254

# How long used and unused links, and expired sessions, are kept.
LINK_RETENTION = "1 day"
EXPIRED_SESSION_RETENTION = "7 days"


class InvalidEmail(ValueError):
    pass


class LinkLimited(Exception):
    """Too many sign-in emails, for this address or in total."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(f"retry after {retry_after_seconds} s")
        self.retry_after_seconds = retry_after_seconds


class SignInRefused(Exception):
    """A link or a session cannot be used. `code` is a refusal code (app/refusals.py)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Account:
    """An account and the address its mailbox confirmed."""

    id: str
    email: str

    @property
    def is_owner(self) -> bool:
        return bool(settings.owner_email) and self.email == settings.owner_email


@dataclass(frozen=True)
class NewSession:
    token: str
    account: Account


def normalize_email(value: str) -> str:
    """The address's one canonical form: ASCII, trimmed, lower-case. Or InvalidEmail."""
    if not value.isascii():  # first: strip() and lower() both act on non-ASCII characters
        raise InvalidEmail(value)
    email = value.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or "=?" in email or not _EMAIL.fullmatch(email):
        raise InvalidEmail(value)
    return email


def check_configuration() -> None:
    """Put OWNER_EMAIL in its canonical form; raise RuntimeError when it has none,
    or when a link would live less than the limits' one-hour window."""
    if settings.owner_email:
        try:
            settings.owner_email = normalize_email(settings.owner_email)
        except InvalidEmail:
            raise RuntimeError("OWNER_EMAIL is not a valid email address") from None
    if settings.sign_in_link_minutes < 60:
        raise RuntimeError("SIGN_IN_LINK_MINUTES must be at least 60, the window of the sign-in limits")


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def _well_formed(token: str) -> bool:
    return _TOKEN.fullmatch(token) is not None


def _engine() -> AsyncEngine:
    from app.database import engine

    return engine


async def create_link(email: str) -> str:
    """Record a sign-in link for a normalized address and return its token.

    Counts the links of the last hour under a lock, so two concurrent requests
    cannot both take the last place, and raises LinkLimited past a limit. The
    window is one hour and a link lives no less (`check_configuration`), so an
    address at its limit still holds a link that works. The caller discards the
    link if its email certainly did not leave.
    """
    token = secrets.token_urlsafe(TOKEN_BYTES)
    async with _engine().begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('app.sign_in_link'))"))
        row = (
            await conn.execute(
                text(
                    "SELECT count(*) AS total, "
                    "  count(*) FILTER (WHERE email = :email) AS for_address, "
                    "  extract(epoch FROM clock_timestamp() - min(created_at)) AS oldest_age, "
                    "  extract(epoch FROM clock_timestamp() - min(created_at) FILTER (WHERE email = :email)) "
                    "    AS address_oldest_age, "
                    "  extract(epoch FROM clock_timestamp() - max(created_at) FILTER (WHERE email = :email)) "
                    "    AS address_latest_age "
                    "FROM app.sign_in_link WHERE created_at > clock_timestamp() - interval '1 hour'"
                ),
                {"email": email},
            )
        ).one()
        waits = []
        if row.total >= settings.sign_in_emails_per_hour:
            waits.append(3600 - float(row.oldest_age))
        if row.for_address >= settings.sign_in_emails_per_address_per_hour:
            waits.append(3600 - float(row.address_oldest_age))
        if row.address_latest_age is not None:
            remaining = settings.sign_in_email_interval_seconds - float(row.address_latest_age)
            if remaining > 0:
                waits.append(remaining)
        if waits:
            raise LinkLimited(max(1, math.ceil(max(waits))))
        await conn.execute(
            text(
                "INSERT INTO app.sign_in_link (token_hash, email, created_at, expires_at) "
                "VALUES (:hash, :email, clock_timestamp(), "
                "        clock_timestamp() + make_interval(mins => :minutes))"
            ),
            {"hash": _hash(token), "email": email, "minutes": settings.sign_in_link_minutes},
        )
    return token


async def _open_session(conn: AsyncConnection, email: str) -> NewSession:
    """Create the account for the address if it has none, and start a session."""
    account_id = (
        await conn.execute(
            text(
                "INSERT INTO app.account (id, email, created_at, last_sign_in_at) "
                "VALUES (:id, :email, clock_timestamp(), clock_timestamp()) "
                "ON CONFLICT (email) DO UPDATE SET last_sign_in_at = clock_timestamp() RETURNING id"
            ),
            {"id": uuid.uuid4(), "email": email},
        )
    ).scalar_one()
    token = secrets.token_urlsafe(TOKEN_BYTES)
    await conn.execute(
        text(
            "INSERT INTO app.session (token_hash, account_id, created_at, expires_at, ends_at) "
            "SELECT :hash, :account, t.now, "
            "       least(t.now + make_interval(days => :idle), t.now + make_interval(days => :longest)), "
            "       t.now + make_interval(days => :longest) FROM (SELECT clock_timestamp() AS now) t"
        ),
        {"hash": _hash(token), "account": account_id, "idle": settings.session_idle_days,
         "longest": settings.session_max_days},
    )
    return NewSession(token, Account(id=str(account_id), email=email))


async def discard_link(token: str) -> None:
    """Forget a link whose email certainly did not leave: it counts towards no limit."""
    async with _engine().begin() as conn:
        await conn.execute(text("DELETE FROM app.sign_in_link WHERE token_hash = :hash"), {"hash": _hash(token)})


async def use_link(token: str) -> NewSession:
    """Exchange a link's token for a session, once.

    The conditional update decides: when several requests race with the same
    token, one of them gets the row and the others get nothing. The address's
    other links keep working until they expire, so someone who asks for links
    in another person's name cannot lock that person out. A refusal rolls
    everything back. The domain list is loaded first: loading it inside would
    take a second connection from the pool while this one holds the row.
    """
    if not _well_formed(token):
        raise SignInRefused("invalid_link")
    listed = await disposable_domains()
    async with _engine().begin() as conn:
        email = (
            await conn.execute(
                text(
                    "UPDATE app.sign_in_link SET used_at = clock_timestamp() "
                    "WHERE token_hash = :hash AND used_at IS NULL AND expires_at > clock_timestamp() "
                    "RETURNING email"
                ),
                {"hash": _hash(token)},
            )
        ).scalar_one_or_none()
        if email is None:
            raise SignInRefused("invalid_link")
        if is_listed(email, listed):
            raise SignInRefused("disposable_email")
        return await _open_session(conn, email)


# A session's end once it is used now: idle days from now, at most its absolute end.
_RENEWED = "least(clock_timestamp() + make_interval(days => :idle), s.ends_at)"


async def account_for_session(token: str) -> Account:
    """The account of a live session, which this use renews, or SignInRefused.

    The renewal is written only when it moves the end by more than a day, so a
    session in use costs one write a day.
    """
    if not _well_formed(token):
        raise SignInRefused("invalid_token")
    async with _engine().begin() as conn:
        values = {"hash": _hash(token), "idle": settings.session_idle_days}
        row = (
            await conn.execute(
                text(
                    "SELECT a.id, a.email, s.expires_at > clock_timestamp() AS live, "
                    f"  {_RENEWED} - s.expires_at > interval '1 day' AS renewable "
                    "FROM app.session s JOIN app.account a ON a.id = s.account_id "
                    "WHERE s.token_hash = :hash"
                ),
                values,
            )
        ).first()
        if row is None:
            raise SignInRefused("invalid_token")
        if not row.live:
            raise SignInRefused("session_expired")
        if row.renewable:
            await conn.execute(
                text(f"UPDATE app.session s SET expires_at = {_RENEWED} "
                     "WHERE s.token_hash = :hash AND s.expires_at > clock_timestamp()"),
                values,
            )
    return Account(id=str(row.id), email=row.email)


async def end_session(token: str) -> None:
    async with _engine().begin() as conn:
        await conn.execute(text("DELETE FROM app.session WHERE token_hash = :hash"), {"hash": _hash(token)})


async def sweep() -> None:
    """Delete links older than a day and sessions expired for more than a week."""
    async with _engine().begin() as conn:
        await conn.execute(text(
            f"DELETE FROM app.sign_in_link WHERE created_at < clock_timestamp() - interval '{LINK_RETENTION}'"))
        await conn.execute(text(
            "DELETE FROM app.session WHERE expires_at < "
            f"clock_timestamp() - interval '{EXPIRED_SESSION_RETENTION}'"))


# Operator commands (scripts/accounts.py)


async def open_session_for(email: str) -> NewSession:
    """A session for an address, without an email; creates the account if needed."""
    async with _engine().begin() as conn:
        return await _open_session(conn, normalize_email(email))


async def list_accounts() -> list[tuple[str, str, datetime, datetime | None, int]]:
    """(id, email, created_at, last_sign_in_at, live sessions) of every account."""
    async with _engine().connect() as conn:
        rows = await conn.execute(text(
            "SELECT a.id, a.email, a.created_at, a.last_sign_in_at, "
            "  (SELECT count(*) FROM app.session s WHERE s.account_id = a.id AND s.expires_at > clock_timestamp()) "
            "FROM app.account a ORDER BY a.created_at"))
        return [(str(r[0]), r[1], r[2], r[3], r[4]) for r in rows]


async def end_sessions_of(email: str) -> int:
    async with _engine().begin() as conn:
        result = await conn.execute(
            text("DELETE FROM app.session WHERE account_id = (SELECT id FROM app.account WHERE email = :email)"),
            {"email": normalize_email(email)},
        )
        return result.rowcount


async def delete_account(email: str) -> bool:
    """Delete the account, its sessions and its links. Its spending stays in the ledger."""
    address = normalize_email(email)
    async with _engine().begin() as conn:
        await conn.execute(text("DELETE FROM app.sign_in_link WHERE email = :email"), {"email": address})
        result = await conn.execute(text("DELETE FROM app.account WHERE email = :email"), {"email": address})
        return result.rowcount > 0
