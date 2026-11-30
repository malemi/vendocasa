"""Seed a migrated database for the browser journeys.

Imports one synthetic semester (tests/omi_fixtures.py) through the real
importer, and replaces three synthetic sales in zone MI00000001, where the test
addresses fall. The owner needs no seeding: an account appears when its address
signs in. Running the seed again changes nothing.
"""

from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, text

from app.db_url import sync_database_url
from scripts.import_omi import discover_and_import_all
from tests.omi_fixtures import make_archive

SEED_NOTE = "e2e synthetic sale"
SALES = [
    (date(2024, 3, 15), 210_000, "A/2", 4.5, 85),
    (date(2024, 6, 2), 189_000, "A/3", 4.0, 78),
    (date(2024, 9, 20), 232_500, "A/2", 5.0, 92),
]


def seed(database_url: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        make_archive(Path(tmp))
        failures = discover_and_import_all(tmp, database_url)
    if failures:
        raise RuntimeError(f"{failures} synthetic semesters failed to import")

    engine = create_engine(sync_database_url(database_url))
    try:
        with engine.begin() as conn:
            # The sign-in limits are production's; an earlier run must not use them up.
            conn.execute(text("DELETE FROM app.sign_in_link"))
            conn.execute(text("DELETE FROM omi.transactions WHERE notes = :n"), {"n": SEED_NOTE})
            conn.execute(
                text(
                    "INSERT INTO omi.transactions (transaction_date, transaction_type, declared_price, "
                    "municipality, omi_zone, link_zona, cadastral_category, cadastral_vani, cadastral_mq, notes) "
                    "VALUES (:d, 'compravendita', :p, 'MILANO', 'B01', 'MI00000001', :c, :v, :mq, :n)"
                ),
                [{"d": d, "p": p, "c": c, "v": v, "mq": mq, "n": SEED_NOTE} for d, p, c, v, mq in SALES],
            )
    finally:
        engine.dispose()
