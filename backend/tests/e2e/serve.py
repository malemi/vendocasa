"""Run the real backend for the browser journeys (frontend/e2e/).

    .venv/bin/python -m tests.e2e.serve

It uses the development database and mail catcher of docker-compose.yml unless
the environment names others, as the server rehearsal's does
(deploy/compose.harness.yaml). The database must already be migrated
(`alembic upgrade head`). The server seeds it (tests/e2e/seed.py), replaces the
model provider and the public geocoders with tests/e2e/substitute.py, and
serves the API with one worker, as production does. Sign-in is real: the
emails go to the mail catcher.

E2E_API_HOST and E2E_API_PORT set the listen address (127.0.0.1:8000 by default).

Two settings differ from production, for the journeys only: request quotas
are higher, so a journey can fill a conversation to its 50-message limit, and
uploads expire after E2E_UPLOAD_TTL_SECONDS (default 4), so the re-upload
journey does not wait 30 minutes. The sign-in limits are production's.
"""

from __future__ import annotations

import os
import sys

OWNER_EMAIL = "owner@vendocasa.test"

DEVELOPMENT = {
    "DATABASE_URL": "postgresql+psycopg://vendocasa:vendocasa@127.0.0.1:5432/vendocasa",
    "PUBLIC_URL": "http://127.0.0.1:4173",
    "CORS_ORIGINS": "http://127.0.0.1:4173,http://localhost:4173",
    "SMTP_HOST": "127.0.0.1",
    "SMTP_PORT": "1025",
    "SMTP_SECURITY": "none",
    "SMTP_SENDER": "noreply@vendocasa.test",
}
JOURNEYS = {
    "OWNER_EMAIL": OWNER_EMAIL,
    "ANTHROPIC_API_KEY": "e2e-substitute-never-sent",
    "RATE_LIMIT_PER_MINUTE": "200",
    "RATE_LIMIT_PER_DAY": "2000",
}


def main() -> int:
    # Settings are read when app.config is first imported, so the environment
    # comes first.
    for name, value in DEVELOPMENT.items():
        os.environ.setdefault(name, value)
    os.environ.update(JOURNEYS)

    from tests.e2e.seed import seed

    seed(os.environ["DATABASE_URL"])

    import uvicorn

    from app.services import agent, document_store
    from app.services.geocoder import ItalianGeocoder
    from tests.e2e import substitute

    agent.AsyncAnthropic = substitute.SubstituteAnthropic
    ItalianGeocoder.geocode = substitute.geocode
    document_store.TTL_SECONDS = int(os.environ.get("E2E_UPLOAD_TTL_SECONDS", "4"))

    from app.main import app

    uvicorn.run(
        app,
        host=os.environ.get("E2E_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("E2E_API_PORT", "8000")),
        workers=1,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
