"""Accounts, sign-in links and sessions on real PostgreSQL (backend/app/services/accounts.py).

Runs only when TEST_DATABASE_URL points at a disposable PostGIS database. The
fixture runs every migration on an empty database.
"""

from __future__ import annotations

import asyncio
import hashlib
import multiprocessing
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.db_url import async_database_url, sync_database_url
from app.services import accounts, disposable_domains
from app.services.accounts import LinkLimited, SignInRefused

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set")

ADDRESS = "mario@example.com"
TABLES = ("app.session", "app.sign_in_link", "app.account")


@pytest.fixture(scope="module")
def migrated():
    from scripts.import_omi import init_schema

    engine = create_engine(sync_database_url(TEST_DATABASE_URL))
    with engine.begin() as conn:
        for schema in ("app", "omi"):
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
    init_schema(TEST_DATABASE_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def db(migrated, monkeypatch):
    """Empty identity tables, and the service on its own engine with production's limits."""
    engine = create_async_engine(async_database_url(TEST_DATABASE_URL), poolclass=NullPool)
    monkeypatch.setattr(accounts, "_engine", lambda: engine)
    for name, value in (("sign_in_emails_per_hour", 20), ("sign_in_emails_per_address_per_hour", 5),
                        ("sign_in_email_interval_seconds", 60), ("sign_in_link_minutes", 60),
                        ("session_idle_days", 30), ("session_max_days", 180)):
        monkeypatch.setattr(settings, name, value)
    with migrated.begin() as conn:
        for table in TABLES:
            conn.execute(text(f"DELETE FROM {table}"))
    yield migrated


def scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def run(engine, sql, **params):
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def age_links(engine, seconds: int, where: str = "true") -> None:
    run(engine, "UPDATE app.sign_in_link SET created_at = created_at - make_interval(secs => :s), "
                f"expires_at = expires_at - make_interval(secs => :s) WHERE {where}", s=seconds)


# Links


@pytest.mark.asyncio
async def test_a_link_signs_in_once_and_creates_the_account(db):
    token = await accounts.create_link(ADDRESS)
    assert scalar(db, "SELECT count(*) FROM app.account") == 0  # nothing exists before the link is used
    session = await accounts.use_link(token)
    assert session.account.email == ADDRESS
    assert await accounts.account_for_session(session.token) == session.account
    with pytest.raises(SignInRefused) as info:
        await accounts.use_link(token)
    assert info.value.code == "invalid_link"
    assert scalar(db, "SELECT count(*) FROM app.account") == 1
    assert scalar(db, "SELECT count(*) FROM app.session") == 1


@pytest.mark.asyncio
async def test_a_returning_address_reaches_the_same_account_in_any_letter_case(db):
    first = await accounts.use_link(await accounts.create_link(accounts.normalize_email("Mario@Example.com")))
    age_links(db, 120)
    second = await accounts.use_link(await accounts.create_link(accounts.normalize_email(" MARIO@example.COM ")))
    assert first.account == second.account
    assert first.token != second.token
    assert await accounts.account_for_session(first.token) == await accounts.account_for_session(second.token)


@pytest.mark.asyncio
async def test_unknown_altered_and_expired_links_are_refused(db):
    token = await accounts.create_link(ADDRESS)
    altered = token[:-1] + ("A" if token[-1] != "A" else "B")
    for bad in (altered, "x" * 43, "", "not a token", token + "A", token[:-1], "è" * 43):
        with pytest.raises(SignInRefused) as info:
            await accounts.use_link(bad)
        assert info.value.code == "invalid_link"
    age_links(db, settings.sign_in_link_minutes * 60 + 1)
    with pytest.raises(SignInRefused) as info:
        await accounts.use_link(token)
    assert info.value.code == "invalid_link"
    assert scalar(db, "SELECT count(*) FROM app.account") == 0


@pytest.mark.asyncio
async def test_one_use_wins_when_several_race(db):
    token = await accounts.create_link(ADDRESS)
    results = await asyncio.gather(*(accounts.use_link(token) for _ in range(8)), return_exceptions=True)
    won = [r for r in results if not isinstance(r, Exception)]
    lost = [r for r in results if isinstance(r, SignInRefused)]
    assert (len(won), len(lost)) == (1, 7)
    assert scalar(db, "SELECT count(*) FROM app.session") == 1


@pytest.mark.asyncio
async def test_two_links_of_a_new_address_used_together_both_work_and_make_one_account(db):
    for _ in range(10):
        run(db, "DELETE FROM app.sign_in_link")
        run(db, "DELETE FROM app.account")
        first = await accounts.create_link(ADDRESS)
        age_links(db, 61)
        second = await accounts.create_link(ADDRESS)
        one, two = await asyncio.gather(accounts.use_link(first), accounts.use_link(second))
        assert one.account == two.account and one.token != two.token
        assert scalar(db, "SELECT count(*) FROM app.account") == 1


@pytest.mark.asyncio
async def test_a_domain_listed_after_the_request_is_refused_at_use_and_leaves_no_account(db):
    token = await accounts.create_link(ADDRESS)
    disposable_domains.set_domains_for_tests({"example.com"})
    with pytest.raises(SignInRefused) as info:
        await accounts.use_link(token)
    assert info.value.code == "disposable_email"
    assert scalar(db, "SELECT count(*) FROM app.account") == 0
    assert scalar(db, "SELECT count(*) FROM app.session") == 0


# Email limits


@pytest.mark.asyncio
async def test_an_address_gets_one_link_a_minute(db):
    await accounts.create_link(ADDRESS)
    with pytest.raises(LinkLimited) as info:
        await accounts.create_link(ADDRESS)
    assert 1 <= info.value.retry_after_seconds <= 60
    await accounts.create_link("luisa@example.com")  # another address is not affected
    age_links(db, 61)
    await accounts.create_link(ADDRESS)


@pytest.mark.asyncio
async def test_an_address_gets_five_links_an_hour(db):
    for _ in range(5):
        await accounts.create_link(ADDRESS)
        age_links(db, 61)
    with pytest.raises(LinkLimited) as info:
        await accounts.create_link(ADDRESS)
    assert 3000 < info.value.retry_after_seconds <= 3600
    await accounts.create_link("luisa@example.com")
    age_links(db, 3600)
    await accounts.create_link(ADDRESS)


@pytest.mark.asyncio
async def test_all_addresses_together_get_twenty_links_an_hour(db):
    for i in range(20):
        await accounts.create_link(f"a{i}@example.com")
    with pytest.raises(LinkLimited) as info:
        await accounts.create_link("a20@example.com")
    assert 3500 < info.value.retry_after_seconds <= 3600
    age_links(db, 3601, "email = 'a0@example.com'")
    await accounts.create_link("a20@example.com")
    with pytest.raises(LinkLimited):
        await accounts.create_link("a21@example.com")


@pytest.mark.asyncio
async def test_a_used_link_still_counts(db):
    for i in range(20):
        await accounts.use_link(await accounts.create_link(f"a{i}@example.com"))
    with pytest.raises(LinkLimited):
        await accounts.create_link("a20@example.com")


@pytest.mark.asyncio
async def test_the_limits_survive_a_restart(db, monkeypatch):
    await accounts.create_link(ADDRESS)
    fresh = create_async_engine(async_database_url(TEST_DATABASE_URL), poolclass=NullPool)
    monkeypatch.setattr(accounts, "_engine", lambda: fresh)
    with pytest.raises(LinkLimited):
        await accounts.create_link(ADDRESS)


def _race(url: str, prefix: str, barrier, results) -> None:
    """In its own process: 15 concurrent requests for different addresses."""
    engine = create_async_engine(async_database_url(url), poolclass=NullPool)
    accounts._engine = lambda: engine

    async def attempt() -> int:
        outcomes = await asyncio.gather(
            *(accounts.create_link(f"{prefix}{i}@example.com") for i in range(15)), return_exceptions=True)
        unexpected = [o for o in outcomes if isinstance(o, Exception) and not isinstance(o, LinkLimited)]
        if unexpected:
            raise unexpected[0]
        return sum(isinstance(o, str) for o in outcomes)

    barrier.wait()
    results.put(asyncio.run(attempt()))


def test_two_processes_racing_never_pass_the_total(db):
    context = multiprocessing.get_context("spawn")
    barrier, results = context.Barrier(2), context.Queue()
    processes = [context.Process(target=_race, args=(TEST_DATABASE_URL, prefix, barrier, results))
                 for prefix in ("p", "q")]
    for process in processes:
        process.start()
    created = [results.get(timeout=60) for _ in processes]
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0
    assert sum(created) == 20
    assert scalar(db, "SELECT count(*) FROM app.sign_in_link") == 20


# Sessions


@pytest.mark.asyncio
async def test_sessions_end_by_sign_out_expiry_and_deletion(db):
    kept = await accounts.open_session_for(ADDRESS)
    signed_out = await accounts.open_session_for(ADDRESS)
    await accounts.end_session(signed_out.token)
    with pytest.raises(SignInRefused) as info:
        await accounts.account_for_session(signed_out.token)
    assert info.value.code == "invalid_token"
    assert await accounts.account_for_session(kept.token) == kept.account  # other devices stay signed in

    run(db, "UPDATE app.session SET expires_at = now() - interval '1 second'")
    with pytest.raises(SignInRefused) as info:
        await accounts.account_for_session(kept.token)
    assert info.value.code == "session_expired"

    again = await accounts.open_session_for(ADDRESS)
    assert await accounts.delete_account(ADDRESS)
    with pytest.raises(SignInRefused) as info:
        await accounts.account_for_session(again.token)
    assert info.value.code == "invalid_token"
    assert not await accounts.delete_account(ADDRESS)
    assert scalar(db, "SELECT count(*) FROM app.session") == 0


def age_session(engine, days: float) -> None:
    run(engine, "UPDATE app.session SET created_at = created_at - make_interval(secs => :s), "
                "expires_at = expires_at - make_interval(secs => :s), ends_at = ends_at - make_interval(secs => :s)",
        s=days * 86_400)


def days_left(engine) -> float:
    return float(scalar(engine, "SELECT extract(epoch FROM expires_at - clock_timestamp()) / 86400 FROM app.session"))


@pytest.mark.asyncio
async def test_a_session_ends_after_thirty_days_without_use(db):
    session = await accounts.open_session_for(ADDRESS)
    assert abs(days_left(db) - 30) < 0.01
    age_session(db, 29.9)
    assert await accounts.account_for_session(session.token) == session.account
    age_session(db, 30.1)
    with pytest.raises(SignInRefused) as info:
        await accounts.account_for_session(session.token)
    assert info.value.code == "session_expired"


@pytest.mark.asyncio
async def test_use_renews_a_session_at_most_once_a_day(db):
    session = await accounts.open_session_for(ADDRESS)
    age_session(db, 0.5)
    await accounts.account_for_session(session.token)
    assert abs(days_left(db) - 29.5) < 0.01  # less than a day gained: not written
    age_session(db, 10)
    await accounts.account_for_session(session.token)
    assert abs(days_left(db) - 30) < 0.01


@pytest.mark.asyncio
async def test_a_session_in_use_still_ends_180_days_after_sign_in(db):
    session = await accounts.open_session_for(ADDRESS)
    for _ in range(8):
        age_session(db, 20)
        await accounts.account_for_session(session.token)
    assert abs(days_left(db) - 20) < 0.01  # day 160: the absolute end is nearer than thirty days
    age_session(db, 19.9)
    assert await accounts.account_for_session(session.token) == session.account
    age_session(db, 0.2)
    with pytest.raises(SignInRefused) as info:
        await accounts.account_for_session(session.token)
    assert info.value.code == "session_expired"


@pytest.mark.asyncio
async def test_the_absolute_end_also_bounds_a_new_session(db, monkeypatch):
    monkeypatch.setattr(settings, "session_idle_days", 200)
    session = await accounts.open_session_for(ADDRESS)
    assert abs(days_left(db) - 180) < 0.01
    assert await accounts.account_for_session(session.token) == session.account


@pytest.mark.asyncio
async def test_an_address_at_its_limit_still_holds_a_link_that_works_also_after_a_sign_in(db):
    tokens = []
    for _ in range(5):
        tokens.append(await accounts.create_link(ADDRESS))
        age_links(db, 61)
    with pytest.raises(LinkLimited):
        await accounts.create_link(ADDRESS)
    await accounts.use_link(tokens[0])
    with pytest.raises(LinkLimited):
        await accounts.create_link(ADDRESS)
    assert (await accounts.use_link(tokens[-1])).account.email == ADDRESS


@pytest.mark.asyncio
async def test_undelivered_links_never_work_and_count_for_nothing(db):
    for _ in range(25):
        token = await accounts.create_link(ADDRESS)
        await accounts.discard_link(token)
        with pytest.raises(SignInRefused):
            await accounts.use_link(token)
    assert scalar(db, "SELECT count(*) FROM app.sign_in_link") == 0
    assert (await accounts.use_link(await accounts.create_link(ADDRESS))).account.email == ADDRESS


@pytest.mark.asyncio
async def test_malformed_tokens_never_reach_the_database(db, monkeypatch):
    monkeypatch.setattr(accounts, "_engine", lambda: pytest.fail("the database was queried"))
    for bad in ("", "x", "x" * 42, "x" * 44, "x" * 42 + "'", "è" * 43):
        with pytest.raises(SignInRefused):
            await accounts.account_for_session(bad)


@pytest.mark.asyncio
async def test_an_unreachable_database_raises_and_never_admits(db, monkeypatch):
    session = await accounts.open_session_for(ADDRESS)
    broken = create_async_engine("postgresql+psycopg_async://nobody:wrong@127.0.0.1:1/none")
    monkeypatch.setattr(accounts, "_engine", lambda: broken)
    for operation in (accounts.account_for_session(session.token), accounts.use_link("x" * 43),
                      accounts.create_link(ADDRESS)):
        with pytest.raises(Exception) as info:
            await operation
        assert not isinstance(info.value, (SignInRefused, LinkLimited))


@pytest.mark.asyncio
async def test_a_link_is_used_with_a_single_connection_and_no_domain_list_loaded(db, monkeypatch):
    # Loading the list inside the transaction would wait for a second connection
    # while this one holds the link's row: many such requests stall the API.
    import app.database

    engine = create_async_engine(async_database_url(TEST_DATABASE_URL), pool_size=1, max_overflow=0, pool_timeout=3)
    monkeypatch.setattr(app.database, "engine", engine)
    monkeypatch.setattr(accounts, "_engine", lambda: engine)
    token = await accounts.create_link(ADDRESS)
    disposable_domains.set_domains_for_tests(None)
    try:
        assert (await accounts.use_link(token)).account.email == ADDRESS
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_a_domain_list_that_cannot_be_loaded_leaves_the_link_unused(db, monkeypatch):
    token = await accounts.create_link(ADDRESS)

    async def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr(accounts, "disposable_domains", broken)
    with pytest.raises(RuntimeError):
        await accounts.use_link(token)
    monkeypatch.undo()
    engine = create_async_engine(async_database_url(TEST_DATABASE_URL), poolclass=NullPool)
    monkeypatch.setattr(accounts, "_engine", lambda: engine)
    assert (await accounts.use_link(token)).account.email == ADDRESS


@pytest.mark.asyncio
async def test_deleting_an_account_deletes_its_links(db):
    token = await accounts.create_link(ADDRESS)
    await accounts.open_session_for(ADDRESS)
    other = await accounts.create_link("luisa@example.com")
    assert await accounts.delete_account(ADDRESS)
    with pytest.raises(SignInRefused):
        await accounts.use_link(token)
    assert (await accounts.use_link(other)).account.email == "luisa@example.com"


@pytest.mark.asyncio
async def test_operator_commands_list_and_end_sessions(db):
    await accounts.open_session_for(ADDRESS)
    await accounts.open_session_for(ADDRESS)
    (_id, email, _created, _last, live), = await accounts.list_accounts()
    assert (email, live) == (ADDRESS, 2)
    assert await accounts.end_sessions_of(" MARIO@example.com ") == 2
    assert (await accounts.list_accounts())[0][4] == 0


# Storage


@pytest.mark.asyncio
async def test_only_hashes_are_stored(db):
    link = await accounts.create_link(ADDRESS)
    session = await accounts.use_link(link)
    with db.connect() as conn:
        dump = "".join(str(row) for table in TABLES for row in conn.execute(text(f"SELECT t::text FROM {table} t")))
        stored = {bytes(h) for table in ("app.sign_in_link", "app.session")
                  for (h,) in conn.execute(text(f"SELECT token_hash FROM {table}"))}
    for token in (link, session.token):
        assert token not in dump
        assert token.encode().hex() not in dump
    assert stored == {hashlib.sha256(link.encode()).digest(), hashlib.sha256(session.token.encode()).digest()}


@pytest.mark.parametrize("email", ["Mario@example.com", " mario@example.com", "mario@example.com ", ""])
def test_the_database_refuses_an_address_that_is_not_normalized(db, email):
    with pytest.raises(IntegrityError):
        run(db, "INSERT INTO app.account (id, email) VALUES (gen_random_uuid(), :e)", e=email)


@pytest.mark.asyncio
async def test_the_sweep_deletes_old_links_and_long_expired_sessions_only(db):
    await accounts.create_link("old@example.com")
    age_links(db, 86_400 + 60)
    await accounts.create_link("recent@example.com")
    live = await accounts.open_session_for(ADDRESS)
    await accounts.open_session_for("a@example.com")
    await accounts.open_session_for("b@example.com")
    run(db, "UPDATE app.session SET expires_at = now() - interval '8 days' WHERE account_id = "
            "(SELECT id FROM app.account WHERE email = 'a@example.com')")
    run(db, "UPDATE app.session SET expires_at = now() - interval '6 days' WHERE account_id = "
            "(SELECT id FROM app.account WHERE email = 'b@example.com')")
    await accounts.sweep()
    assert scalar(db, "SELECT string_agg(email, ',') FROM app.sign_in_link") == "recent@example.com"
    assert scalar(db, "SELECT count(*) FROM app.session") == 2
    assert await accounts.account_for_session(live.token) == live.account
    assert scalar(db, "SELECT count(*) FROM app.account") == 3  # accounts are never swept
