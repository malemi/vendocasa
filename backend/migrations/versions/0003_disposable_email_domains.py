"""Disposable email domains, refused at sign-in (app/services/disposable_domains.py).

`app.disposable_email_domains` is loaded from backend/data/disposable_domains.txt.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-25
"""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

DOMAINS_FILE = Path(__file__).resolve().parents[2] / "data" / "disposable_domains.txt"


def read_vendored_domains(path: Path = DOMAINS_FILE) -> list[str]:
    domains = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().lower()
        if line and not line.startswith("#"):
            domains.append(line)
    return sorted(set(domains))


def upgrade() -> None:
    op.execute("CREATE TABLE IF NOT EXISTS app.disposable_email_domains (domain TEXT PRIMARY KEY)")
    op.execute("REVOKE ALL ON app.disposable_email_domains FROM PUBLIC")

    # The table is new in this migration, so it is empty here; the refresh
    # script (scripts/refresh_disposable_domains.py) replaces its contents later.
    table = sa.table("disposable_email_domains", sa.column("domain", sa.Text), schema="app")
    op.bulk_insert(table, [{"domain": d} for d in read_vendored_domains()])


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS app.disposable_email_domains")
