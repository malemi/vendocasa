"""The `app` schema for application state, and nothing for PUBLIC in `app` or `omi`.

The backend's role owns both schemas and everything in them. No other role has
a reason to reach them, so PUBLIC, which includes any role added later, holds no
privilege on either schema or on the objects in it, Alembic's version table
included. Each later migration revokes PUBLIC's privileges on what it creates.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-25
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMAS = ("app", "omi")


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS app")
    for schema in SCHEMAS:
        op.execute(f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC")
        op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM PUBLIC")
        op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA {schema} FROM PUBLIC")


def downgrade() -> None:
    # Revoked privileges are not restored, and the `app` schema stays because
    # it holds Alembic's version table.
    pass
