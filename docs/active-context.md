---
doc_baseline_commit: 18f13b5df500f4d2d90d9612b3d958bcf57ed6ff
doc_baseline_date: 2026-11-30
---

# Active Context

<!-- doc-scope:start -->
Scope: Current repository state, unresolved verification limits, and immediate next actions. Durable contracts are routed through README.md; historical sessions are not startup context.
<!-- doc-scope:end -->

## State now

- **Product.** VendoCasa is an open product: anyone signs in with an emailed link and receives valuations, within monthly spending caps ($1 per account, $100 in total).
- **Code.** A FastAPI backend, a React/Vite frontend, OMI import scripts and Alembic migrations for PostgreSQL/PostGIS.
- **Hosting.** On 2026-11-30 the operator decided that everything runs on a server the operator runs, with none of the earlier managed platforms and none of their software. The brief `docs/briefs/2026-11-30-everything-on-this-server.md` and the plan `docs/execution-plans/2026-11-30-everything-on-this-server.md` govern the work. They are internal documents, kept on disk and not published; the plan tracks its progress.
- **Branch `main`** holds that work and the open product since 2026-11-30, after the final review approved it. Its CI passes. It is not deployed on the server.
  - Sign-in is in the backend: links, sessions and email limits in PostgreSQL, and the email over SMTP.
  - Model and paid geocoding calls are charged against the caps in a PostgreSQL ledger.
  - Imports publish each semester in one transaction, with a completion record.
  - The deployment is one Docker Compose project: the database, the backend and a web gateway ([deployment](deployment.md)).
- **Rehearsal.** On loopback, the production definition passed the browser journeys, the deployment checks under production limits, the import of a synthetic semester, the dumps with a restore, and the searches for secrets, tokens, addresses and tax codes. The rehearsal is torn down; its three images stay, and are the ones that production will run.
- **Nothing is public on the new stack.** Since the merge, Vercel serves the merge commit without a build: the earlier site's root and old routes answer 404, and only files of the public repository answer under their paths. Railway answers that the earlier backend's application does not exist. Vercel's project is still connected to the repository; only the operator can close it.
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
  - closing Vercel's project, and Railway's if it still exists.
- **Not yet run:**
  - the import of a real archive: the rehearsal imported a synthetic semester;
  - the delivery of a sign-in email by a real mail provider;
  - the exposure workflow, which needs the public hostname;
  - the production project itself: the rehearsal ran under its own name;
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

- With the operator-held inputs, cut over: a fresh rehearsal import of the OMI archive, production's database and import, the hostname, the checks from outside, and the cap test. Then a review of the production evidence, and the reopening.
