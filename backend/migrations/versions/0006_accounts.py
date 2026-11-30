"""Accounts, emailed sign-in links and sessions.

See app/services/accounts.py for the rules. Link and session tokens are stored
only as SHA-256 hashes. An account exists only after its address opened a link.
The spending ledger keeps account IDs as text, without a foreign key, so
deleting an account keeps its spending in the month's totals.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TABLES = ("session", "sign_in_link", "account")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE app.account (
            id               UUID        PRIMARY KEY,
            -- Trimmed and lower-case, so one mailbox has one account.
            email            TEXT        NOT NULL UNIQUE CHECK (email <> '' AND email = lower(btrim(email))),
            created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_sign_in_at  TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE TABLE app.sign_in_link (
            token_hash  BYTEA       PRIMARY KEY CHECK (octet_length(token_hash) = 32),
            email       TEXT        NOT NULL,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at  TIMESTAMPTZ NOT NULL,
            used_at     TIMESTAMPTZ
        )
        """
    )
    # The email limits count the last hour's rows.
    op.execute("CREATE INDEX sign_in_link_created_idx ON app.sign_in_link (created_at)")
    op.execute(
        """
        CREATE TABLE app.session (
            token_hash  BYTEA       PRIMARY KEY CHECK (octet_length(token_hash) = 32),
            account_id  UUID        NOT NULL REFERENCES app.account (id) ON DELETE CASCADE,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at  TIMESTAMPTZ NOT NULL,  -- moves forward while the session is used
            ends_at     TIMESTAMPTZ NOT NULL,  -- fixed at sign-in
            CHECK (expires_at <= ends_at)
        )
        """
    )
    op.execute("CREATE INDEX session_account_idx ON app.session (account_id)")
    for table in TABLES:
        op.execute(f"REVOKE ALL ON app.{table} FROM PUBLIC")


def downgrade() -> None:
    # Recreating accounts would give everyone a new ID, and with it a new
    # monthly allowance. Refuse while any exists.
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM app.account)")).scalar():
        raise RuntimeError("The accounts migration cannot be downgraded while accounts exist.")
    for table in TABLES:
        op.execute(f"DROP TABLE app.{table}")
