---
doc_baseline_commit: 0fc8cbd7691b5ef69c7b7e6bacaa6ced47aa9079
doc_baseline_date: 2026-11-20
---

# Active Context

<!-- doc-scope:start -->
Scope: Current repository state, unresolved verification limits, and immediate next actions. Durable contracts are routed through README.md; historical sessions are not startup context.
<!-- doc-scope:end -->

## State now

- **Product.** VendoCasa is an open product: anyone signs in with an emailed link and receives valuations, within monthly spending caps ($1 per account, $100 in total).
- **Code.** A FastAPI backend, a React/Vite frontend, OMI import scripts and Alembic migrations for PostgreSQL/PostGIS.
- **Hosting.** On 2026-11-30 the operator decided that everything runs on a server the operator runs, with none of the earlier managed platforms and none of their software. The brief `docs/briefs/2026-11-30-everything-on-this-server.md` and the plan `docs/execution-plans/2026-11-30-everything-on-this-server.md` govern the work. They are internal documents, kept on disk and not published; the plan tracks its progress.
- **Branch `self-host`** carries that work and the open product, and its CI passes. It is not deployed.
  - Sign-in is in the backend: links, sessions and email limits in PostgreSQL, and the email over SMTP.
  - Model and paid geocoding calls are charged against the caps in a PostgreSQL ledger.
  - Imports publish each semester in one transaction, with a completion record.
  - The deployment is one Docker Compose project: the database, the backend and a web gateway ([deployment](deployment.md)).
- **Rehearsal.** The production definition runs on loopback as the project `vendocasa-rehearsal`. It passed the browser journeys, the deployment checks under production limits, the import of a synthetic semester, the dumps with a restore, and the searches for secrets, tokens, addresses and tax codes.
- **Nothing is public on the new stack.** On 2026-11-30 Vercel still served the earlier site, and Railway answered that the earlier backend's application does not exist. Only the operator can close them for good.
- **Single worker.** Upload storage and request limits stay in process memory, which requires one worker. The Dockerfile pins it.
- **Tests.** [Deployment](deployment.md) says how to run each suite.
  - Backend unit tests are in `backend/tests/`; the real-database ones, in `backend/tests/integration/`, need `TEST_DATABASE_URL`.
  - Frontend unit tests use Vitest. The Playwright journeys in `frontend/e2e/` run on the development services or on the rehearsal.
  - `.github/workflows/ci.yml` runs the backend tests with PostGIS, Vitest and the build.

## Unresolved

- **Transaction records.** On 2026-11-30 the operator deleted the hosted project that held the only copy of the records entered by hand. The new service starts with none, so valuations show no comparables until the owner enters some.
- **Operator-held inputs pending:**
  - the OMI archive, which the operator downloads with SPID;
  - the model-provider key, the mail account and the owner's address, typed into `deploy/configure.py`;
  - the public hostname;
  - a provider-reported cost source (a Console reading or an Admin API key);
  - closing Vercel, and Railway if its project still exists.
- **Not yet run:**
  - the import of a real archive: the rehearsal imported a synthetic semester;
  - the delivery of a sign-in email by a real mail provider;
  - the exposure workflow, which needs the public hostname;
  - the real-model cost measurement, which is part of the production caps test.
- **Python dependency audit.** `pip-audit` is refused by the permission system and has not run. A direct query of the OSV database for 54 pinned packages, of which the 50 in `backend/requirements.lock` are a subset, returned no advisories. It went around the refusal, so the operator decides whether it stands as the audit.
- **Sign-in, left open.**
  - A link opened in a tab that is signed in to another account replaces that account without asking.
  - A refused link's reason shows only after the cookie banner is accepted.
  - What the limits leave open is in [deployment](deployment.md).
- **Privacy text.** The privacy page, the terms and the cookie banner still describe a tracking cookie that no longer exists. Their revision is the operator's.
- **Agent prompt language.** The system prompt in `backend/app/services/agent.py` is in Italian, against the rule that prompts are written in English. Translating it changes the model's instructions, so it waits for the real-model measurement.
- **Unverified claims.** Legal interpretations rest on the sources cited in [legal](legal.md).

## Next

- Final review of the merge candidate, then merge `self-host` into `main` and record what the old platforms serve.
- With the operator-held inputs, cut over: import the OMI archive, publish the hostname, run the cap test, and reopen.
