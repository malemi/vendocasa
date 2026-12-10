# Deployment Guide

VendoCasa runs on one server that the operator runs: the database, the backend and the site. Nothing of it runs elsewhere. It calls these outside services: the model provider, the mail account's SMTP server, the public geocoders, DNS, and GitHub when the disposable-domain list is refreshed.

## Production architecture

```
visitor -- HTTPS --> host Caddy --> web gateway (Caddy) -- /api --> backend (FastAPI) --> PostgreSQL + PostGIS
                                    the built frontend              |
                                                                    +--> Anthropic API (Claude Sonnet 5.5)
                                                                    +--> geocoders
                                                                    +--> SMTP server (sign-in links)
```

`deploy/compose.yaml` is one Docker Compose project, called `vendocasa-live` in production (a plain `docker compose` in a directory called `vendocasa` must not address it):

| Service | Image | Networks | Published | Limits |
|---|---|---|---|---|
| `db` | `deploy/db.Dockerfile`: the official PostgreSQL 17 image with PostGIS | `data` | none | 1 GiB, 256 processes |
| `backend` | the root `Dockerfile` | `data`, `edge` | none | 768 MiB, 128 processes |
| `web` | `deploy/web.Dockerfile`: the built frontend and Caddy | `edge` | `127.0.0.1:8094` | 128 MiB, 64 processes |
| `import` | the backend image, run by hand | `data` | none | 3 GiB, 128 processes |

- **Networks.** `data` is internal, with no route out. `edge` reaches the internet, on a fixed subnet, so that the gateway can trust exactly one proxy address.
- **Hardening.** Every service runs unprivileged, with a read-only root, no capabilities, no privilege escalation, and `json-file` logs capped at 10 MB in three files.
- **One worker.** The upload store and the request limits live in process memory, so the backend runs one uvicorn worker. The spending ledger, the sessions and the sign-in email limits are in PostgreSQL.
- **Client addresses.** The host Caddy trusts no proxy, so it replaces any `X-Forwarded-For` a visitor sends. The gateway trusts only the `edge` gateway address and replaces the header with the one address the host Caddy observed (`deploy/gateway.Caddyfile`). Per-address limits therefore see the visitor.
- **No HTTP path reaches the database.** Only the gateway publishes a port, on loopback, and it serves the frontend and `/api`. It refuses bodies over 7 MB, and isolates the page from a page that opened it (`Cross-Origin-Opener-Policy`).

## Database

`deploy/db/10-vendocasa.sh` runs once on an empty volume. It creates the role `vendocasa`, which is not a superuser, its database, and the `postgis` extension. The backend, the migrations and the import connect as that role. The superuser is used only inside the container, for dumps and checks.

The schema is managed by Alembic (`backend/migrations/`), with its version table in `app.alembic_version`:

```bash
deploy/compose.sh vendocasa-live run --rm --no-deps -T backend alembic upgrade head
```

The server runs with `log_error_verbosity=terse`, so a refused row, and the account address in it, never reaches the log.

### Importing OMI data

The operator downloads the archives with SPID and puts them in the project's archive folder: a private folder that Git never tracks, `~/vendocasa-data/omi/` unless `make_secrets.py --archives <folder>` names another (it is `OMI_ARCHIVES_DIR` in `compose.env`). The import takes every archive in that folder, so the folder holds only the semesters to import. A folder under the checkout's `data/` stays out of Git through the `data/**/*.zip` rule of `.gitignore`, but `git clean -dX` there would delete it. An archive's own name carries a tax code, so each one is renamed to `omi_<year>_<semester>.zip`, such as `omi_2026_1.zip`; the semester that counts is the one inside it. Then:

```bash
deploy/import.sh vendocasa-live
deploy/backup.sh vendocasa-live on-change
```

`import.sh` refuses any other file name and less than 4 GiB of free disk, runs the `import` service, validates what the database holds, and fails when an archive has no completion record. The service reads the folder read-only, extracts under `~/vendocasa-data/import-work-<project>/`, and reaches only the database. See [the data pipeline](data-pipeline.md).

## Secrets and configuration

Secrets are files of mode 0600 under `~/.config/vendocasa/`, never in the repository, an image or a command line.

1. `python3 deploy/configure.py`, in a terminal on the server, asks the operator for the Anthropic key, the mail account with its password (for Gmail, an app password) and the owner's address. It checks the mail login and the key before it writes `secrets.env`.
2. `deploy/make_secrets.py --production --hostname <hostname>` generates the database passwords once and writes each service's environment file, `compose.env` and the host site. The database keeps the passwords it was created with, so the tool never makes new ones in their place.

Validate with `deploy/compose.sh vendocasa-live config -q`. Plain `config` prints the secrets.

| Variable | Default | Purpose |
|----------|---------|---------|
| `DATABASE_URL` | `postgresql+psycopg://vendocasa:vendocasa@localhost:5432/vendocasa` | PostgreSQL connection. The default is the development database of `docker-compose.yml` |
| `DATA_DIR` | `./data` | The folder of the OMI archives in development; the server's import service reads its own |
| `ANTHROPIC_API_KEY` | *(required)* | The backend refuses to start without it; it is logged only as present or absent |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | Model ID; must have prices in `backend/app/services/pricing.py`, or paid calls refuse |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com` | Any other value refuses startup, so the key cannot be redirected |
| `PUBLIC_URL` | *(required for sign-in)* | The site's origin, which the sign-in link opens. `https`, or `http` on loopback only |
| `SMTP_HOST`, `SMTP_PORT` | none, `587` | The mail server |
| `SMTP_SECURITY` | `starttls` | `starttls` or `tls`, both with a checked certificate. `none` only with a `PUBLIC_URL` on loopback, for a mail catcher |
| `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_SENDER` | | The mail account and the sender. Without `PUBLIC_URL`, `SMTP_HOST` or `SMTP_SENDER`, sign-in answers `503` |
| `OWNER_EMAIL` | | The owner's address. An unusable address refuses startup |
| `SIGN_IN_EMAILS_PER_HOUR` | `20` | Sign-in emails in total: at most 480 a day, inside a consumer Gmail account's 500 |
| `SIGN_IN_EMAILS_PER_ADDRESS_PER_HOUR` | `5` | Per address, besides one a minute (`SIGN_IN_EMAIL_INTERVAL_SECONDS`) |
| `SIGN_IN_REQUESTS_PER_IP_PER_HOUR` / `SIGN_IN_ATTEMPTS_PER_IP` | `5` / `30` | Link requests an hour and link uses every five minutes, per client address |
| `SIGN_IN_LINK_MINUTES` | `60` | A link's life; less refuses startup, because the limits count an hour |
| `SESSION_IDLE_DAYS` / `SESSION_MAX_DAYS` | `30` / `180` | A session's end after its last use, to within a day, because use is recorded at most once a day; and after sign-in |
| `ACCOUNT_MONTHLY_CAP_USD` | `1.0` | Spending cap per account per calendar month (UTC) |
| `GLOBAL_MONTHLY_CAP_USD` | `100.0` | Spending cap for all accounts together per calendar month |
| `CORS_ORIGINS` | `http://localhost:5173` | The site's origin; the frontend calls `/api` on its own origin |
| `GOOGLE_GEOCODING_API_KEY` | | Optional; each Google request is charged to the requesting account |
| `ENABLE_API_DOCS` | `false` | Serves `/docs`, `/redoc` and `/openapi.json` when `true` |
| `RATE_LIMIT_PER_MINUTE` / `RATE_LIMIT_PER_DAY` | `5` / `50` | Chat, upload and direct valuations, per account and per IP independently |
| `ROUTE_REQUESTS_PER_MINUTE` | `60` | Other routes, per account |
| `RATE_LIMIT_GLOBAL_DAILY_MODEL_CALLS` | `2000` | Service-wide model calls per day, a backstop to the dollar caps |
| `AGENT_MAX_TOOL_ROUNDS` | `3` | Model rounds per chat request |
| `AGENT_MAX_TOKENS` | `4096` | Output tokens per model call; adaptive thinking counts toward it |
| `AGENT_CALL_TIMEOUT_SECONDS` | `120` | Per model call; the SDK makes no automatic retries |
| `AGENT_MAX_HISTORY_MESSAGES` | `50` | Messages per chat request |
| `AGENT_MAX_MESSAGE_CHARS` | `4000` | Characters per message |
| `AGENT_MAX_ATTACHMENT_BYTES` | `15728640` | Attachment bytes per chat request |

On the server the backend receives only `DATABASE_URL`, `ANTHROPIC_API_KEY`, `OWNER_EMAIL` and the `SMTP_*` values (`backend.env`), and `PUBLIC_URL` and `CORS_ORIGINS` (`deploy/compose.yaml`). Every other variable has its default there. To change one that is not secret, add it under `environment` of the `backend` service, in a commit: an uncommitted change makes `build.sh` refuse to reuse the images. The Google key has no place on the server yet.

A restart resets the request counters and deletes uploads. Spending, sessions and the email limits survive it. A sweep runs at startup and every five minutes, and settles at its full amount any reservation open for more than 15 minutes. Another runs hourly, and deletes sign-in links older than a day and sessions expired for more than a week.

### Sign-in emails: what the limits leave open

Several client addresses together can use up the hour's total and stop sign-in until the hour passes. One mailbox can receive up to that total, through `+tag` or dot variants of its address. The disposable-domain list does not catch those variants, catch-all domains or domains newer than it. It is refreshed on the server with:

```bash
deploy/compose.sh vendocasa-live run --rm --no-deps -T backend python -m scripts.refresh_disposable_domains --table-only
```

### Accounts

```bash
deploy/compose.sh vendocasa-live run --rm --no-deps -T backend python -m scripts.accounts list
```

`sign-out --email` ends an account's sessions and `delete --email` deletes the account; its spending stays in the ledger. `session --email` opens a session without an email, for checks, and prints a credential.

### Paid-call switch and owner routes

Paid calls start switched off; this is migration 0004. The owner turns them on with `PUT /api/admin/paid-calls` and reads the month's spending with `GET /api/admin/spending`; see [the API](api.md). The site has no page for either, so they are called from the server, with a session that the operator command opens and that never appears in a command's arguments:

```bash
owner() {
  printf 'header = "Authorization: Bearer %s"\n' "$(deploy/compose.sh vendocasa-live run --rm --no-deps -T backend \
    python -m scripts.accounts session --email <the owner's address> | tail -1)" | curl -sS --config - "$@"
}
owner https://<hostname>/api/admin/spending
owner -X PUT -H 'Content-Type: application/json' -d '{"enabled": true}' https://<hostname>/api/admin/paid-calls
deploy/compose.sh vendocasa-live run --rm --no-deps -T backend python -m scripts.accounts sign-out --email <the owner's address>
```

The last line ends every session of the owner, the browser's too.

### Spending made outside the application

Real-provider runs made outside the application, such as a cost measurement, spend from the same provider account. Record each one in the ledger of the month it happened in, so the month's global total stays true:

```bash
deploy/compose.sh vendocasa-live run --rm --no-deps -T backend python -m scripts.record_external_spend --usd 0.42 --month 2026-11 --note "cost measurement"
```

The amount is charged to the scope `external` and to `global`, as an already-settled reservation.

## Deploying

Production runs from a worktree of `main` of its own, never from a development checkout.

1. **Images.** `deploy/build.sh vendocasa-live <db|backend|web>` reuses an image whose inputs equal HEAD's, and otherwise builds one on Docker's default builder. `--reuse-only` never builds: production then runs exactly the bytes that were rehearsed. A build refuses below 5 GiB of free disk. Nothing else builds: Compose fails when an image is missing. Other projects on the server use the same builder, so its cache is never pruned as a whole.
2. **Start.** `deploy/compose.sh vendocasa-live up -d --wait db`, then the migrations and the import, then `up -d --wait`.
3. **Read back.** `deploy/readback.sh vendocasa-live` prints each container's image and its ID, the hardening, the database roles, the effective non-secret settings and the published ports.
4. **Host proxy.** The rendered site, `~/.config/vendocasa/vendocasa-live/host-site.caddy`, is installed as `/etc/caddy/vendocasa.caddy` and imported by `/etc/caddy/Caddyfile`. Keep a backup, run `caddy validate`, then reload once. Other sites on the host share that Caddy, and a reload closes their open WebSocket connections.
5. **Check.** `deploy/check_deployment.py --project vendocasa-live --base-url https://<hostname> --account-domain <domain>` checks access, sessions and client identity, on a backend that has just started, because it uses up the limits of its own loopback addresses. `deploy/search_absent.py vendocasa-live` searches the container logs for tokens, email addresses and tax codes, the latest dumps for tokens and tax codes, and the stored rows for tax codes, and `deploy/scan_evidence.py vendocasa-live <path>` searches kept files for the secrets. The workflow `exposure-probe.yml` probes the server from outside.

**Rollback.** Turn paid calls off, or stop the project (`deploy/compose.sh vendocasa-live stop`), which leaves a closed service. Restore the Caddyfile backup and reload. The database volume and the dumps stay.

### Backups

`deploy/backup.sh` dumps from inside the database container to `~/backups/vendocasa/`, mode 0600:
- `daily`, from the operator's crontab (`17 3 * * *`): schemas `app` and `omi` without the OMI rows; kept 14 days;
- `on-change`, after each import: the OMI rows; the previous dump goes once this one succeeds;
- `restore-test` rebuilds a scratch database from the latest of each and compares the row count of every table that the dumps carry.

No dump carries sign-in links or sessions, so a restore never revives a session; users sign in again. Dumps hold account addresses, so a copy elsewhere must be encrypted. A dump refuses below 3 GiB of free disk, and one that fails keeps every earlier dump.

To restore, start `db` on an empty volume, then run inside its container what `restore-test` runs: `pg_restore -U postgres -d vendocasa --exit-on-error` with the latest `daily` dump, the same with `--data-only` and the latest `on-change` dump. Then start the rest.

## Rehearsal

The same definition runs on loopback as the project `vendocasa-rehearsal`, with its own volumes, secrets and networks, a mail catcher, and a stand-in for the host Caddy:

```bash
python3 deploy/make_secrets.py --rehearsal
deploy/build.sh vendocasa-rehearsal db     # then backend, then web
deploy/compose.sh vendocasa-rehearsal up -d --wait db
deploy/compose.sh vendocasa-rehearsal run --rm --no-deps -T backend alembic upgrade head
deploy/compose.sh vendocasa-rehearsal up -d --wait
python3 deploy/check_deployment.py --project vendocasa-rehearsal --base-url http://127.0.0.1:8098 \
    --account-domain vendocasa.test --mailpit http://127.0.0.1:8096
```

For the browser journeys, recreate the backend with `VENDOCASA_HARNESS=1 deploy/compose.sh vendocasa-rehearsal up -d --no-deps --force-recreate --wait backend`, then run `E2E_APP_URL=http://127.0.0.1:8098 E2E_MAILPIT_URL=http://127.0.0.1:8096 npx playwright test` in `frontend/`. `deploy/compose.sh vendocasa-rehearsal down -v` removes its containers, networks and volumes; its secrets, its dumps and the images stay.

## Local development

```bash
docker compose up -d                      # the database and a mail catcher, on loopback
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-dev.lock
cp .env.example .env                      # DATABASE_URL, ANTHROPIC_API_KEY, ...
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload

cd frontend && npm ci && npm run dev      # http://localhost:5173, /api proxied to localhost:8000
```

Sign-in emails appear in the mail catcher, at `http://127.0.0.1:8025`.

Lock changes: edit `pyproject.toml`, then regenerate both locks with `uv pip compile pyproject.toml [--extra dev] --generate-hashes --python-version 3.12 --python-platform x86_64-manylinux_2_28 -o requirements[-dev].lock`.

### Tests

- **Backend.** `cd backend && .venv/bin/python -m pytest -q`. `tests/integration/` (accounts, ledger, imports, valuations) runs when `TEST_DATABASE_URL` points at a disposable PostGIS database. It drops and recreates `app` and `omi` there, so never point it at a database in use.
- **Frontend.** `cd frontend && npx vitest run && npm run build`.
- **Browser journeys.** Install the browser once with `cd frontend && npx playwright install --only-shell chromium`. With the development database migrated and the mail catcher running, `npx playwright test` builds the frontend, serves it on `127.0.0.1:4173`, and starts `backend/tests/e2e/serve.py` on `127.0.0.1:8000`: the real backend with a synthetic semester. The model provider and the public geocoders are replaced by deterministic stand-ins; the request quotas are higher, and an upload expires after four seconds.

The GitHub Actions workflow (`.github/workflows/ci.yml`) runs the backend tests with a PostGIS service (`postgis/postgis:17-3.5`, which has no arm64 build), Vitest and the build.

## Estimated costs

The server, the database and the mail account add no cost per month to what the operator already runs. Anthropic is pay-as-you-go, at most `GLOBAL_MONTHLY_CAP_USD`, default $100 a month. Each account may spend at most $1 a month, and all accounts together at most $100. Every model call reserves its maximum cost before it starts, so the ledger cannot be overrun by concurrent requests. A spending limit on the Anthropic account itself is a separate safety net that the operator sets.
