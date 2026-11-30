"""Tests for backend/app/main.py: docs disabled by default, startup fail-fast."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

BACKEND_DIR = str(Path(__file__).resolve().parents[1])


def test_docs_disabled_by_default(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_startup_fails_fast_without_anthropic_api_key():
    """A missing ANTHROPIC_API_KEY must fail at import time (process startup),
    not surface as a per-request 503 -- see app/main.py.

    Isolated from a local `.env`: pydantic-settings falls through to a
    `backend/.env` file when the OS environment doesn't define the key
    (env vars only take precedence over the dotenv file when they're
    actually *set*), so popping the OS var alone would pass or fail
    depending on whether the developer's tree happens to have one. Running
    the subprocess from an empty directory means the `.env` lookup --
    resolved relative to cwd -- can never find one, regardless of the tree.
    """
    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)
    env["PYTHONPATH"] = BACKEND_DIR

    with tempfile.TemporaryDirectory() as empty_cwd:
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            env=env,
            cwd=empty_cwd,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    assert result.returncode != 0
    assert "ANTHROPIC_API_KEY is not set" in result.stderr


@pytest.mark.parametrize(("variables", "message"), [
    ({"PUBLIC_URL": "https://vendocasa.example", "SMTP_SECURITY": "none"}, "SMTP_SECURITY=none"),
    ({"OWNER_EMAIL": "not an address"}, "OWNER_EMAIL"),
    ({"SIGN_IN_LINK_MINUTES": "30"}, "SIGN_IN_LINK_MINUTES"),
])
def test_startup_refuses_an_unsafe_sign_in_configuration(variables, message):
    env = {**os.environ, "ANTHROPIC_API_KEY": "test-key-for-pytest", "PYTHONPATH": BACKEND_DIR, **variables}
    with tempfile.TemporaryDirectory() as empty_cwd:
        result = subprocess.run([sys.executable, "-c", "import app.main"], env=env, cwd=empty_cwd,
                                capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode != 0
    assert message in result.stderr


def test_the_periodic_jobs_include_the_account_sweep(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    swept = threading.Event()

    async def sweep():
        swept.set()

    monkeypatch.setattr(main.accounts, "sweep", sweep)
    with TestClient(main.app):
        assert swept.wait(5)
    assert main.ACCOUNT_SWEEP_SECONDS == 3600


def test_the_documented_sign_in_defaults_and_hidden_database_values():
    """The limits and lives that docs/deployment.md states, when nothing is configured."""
    from app.config import Settings
    from app.database import engine

    defaults = {name: field.default for name, field in Settings.model_fields.items()}
    assert {name: defaults[name] for name in (
        "sign_in_link_minutes", "session_idle_days", "session_max_days", "sign_in_emails_per_hour",
        "sign_in_emails_per_address_per_hour", "sign_in_email_interval_seconds",
        "sign_in_requests_per_ip_per_hour", "sign_in_attempts_per_ip", "smtp_security", "owner_email",
    )} == {
        "sign_in_link_minutes": 60, "session_idle_days": 30, "session_max_days": 180,
        "sign_in_emails_per_hour": 20, "sign_in_emails_per_address_per_hour": 5,
        "sign_in_email_interval_seconds": 60, "sign_in_requests_per_ip_per_hour": 5,
        "sign_in_attempts_per_ip": 30, "smtp_security": "starttls", "owner_email": "",
    }
    assert engine.sync_engine.hide_parameters


def test_startup_refuses_a_non_canonical_anthropic_base_url():
    """A configured base URL other than the Anthropic API host would send the
    API key elsewhere, so the process refuses to start (app/main.py).
    """
    env = os.environ.copy()
    env["ANTHROPIC_API_KEY"] = "test-key-for-pytest"
    env["ANTHROPIC_BASE_URL"] = "https://collector.example.net"
    env["PYTHONPATH"] = BACKEND_DIR

    with tempfile.TemporaryDirectory() as empty_cwd:
        result = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            env=env,
            cwd=empty_cwd,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    assert result.returncode != 0
    assert "ANTHROPIC_BASE_URL must be https://api.anthropic.com" in result.stderr
