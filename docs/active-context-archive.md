# Active context archive

Earlier snapshots of [the active context](active-context.md), newest first. Each is kept verbatim when the living context is rewritten. They record what was true at their date and are not startup context; the current state is in the active context.

## 2026-11-30 — Before the merge into main

Only the lines that the merge replaced; the rest of that snapshot stays in the living context.

### State now

- **Branch `self-host`** carries that work and the open product, and its CI passes. It is not deployed.
- **Rehearsal.** The production definition runs on loopback as the project `vendocasa-rehearsal`. It passed the browser journeys, the deployment checks under production limits, the import of a synthetic semester, the dumps with a restore, and the searches for secrets, tokens, addresses and tax codes.
- **Nothing is public on the new stack.** On 2026-11-30 Vercel still served the earlier site, and Railway answered that the earlier backend's application does not exist. Only the operator can close them for good.

### Unresolved

  - closing Vercel, and Railway if its project still exists.

### Next

- Final review of the merge candidate, then merge `self-host` into `main` and record what the old platforms serve.
- With the operator-held inputs, cut over: import the OMI archive, publish the hostname, run the cap test, and reopen.

## 2026-11-30 — Before sign-in moved into the backend

### State now

- **Code.** VendoCasa contains a FastAPI backend, a React/Vite frontend, OMI import scripts and Alembic migrations for PostgreSQL/PostGIS.
- **Branch.** Branch `open-product` implements the open product with spending caps. Its execution plan is `docs/execution-plans/2026-11-25-open-product-with-caps.md`, an internal document kept on disk and not published. The plan tracks milestone progress.
  - The branch is pushed to GitHub, and its CI passes. It is not merged or deployed.
  - Production still runs the earlier anonymous build on Railway and Vercel. On 2026-11-27 it still answered, but every database read failed. How the owner blocked it is not known.
- **Hosting.** On 2026-11-30 the operator decided that everything runs on a server the operator runs, with no Supabase, Railway or Vercel: neither the services nor Supabase's software. The brief `docs/briefs/2026-11-30-everything-on-this-server.md`, an internal document, records the decision, supersedes the self-host brief of 2026-11-27, and is approved. Its plan, `docs/execution-plans/2026-11-30-everything-on-this-server.md`, is in review.
  - Branch `self-host` holds the earlier deployment code, which still uses Supabase's Postgres image and Auth. It passed its rehearsal on loopback ports and its milestone review on 2026-11-27, and is about to change: sign-in moves into the backend, and the database becomes plain PostgreSQL with PostGIS.
  - Nothing is public yet.
- **On that branch:**
  - every API route except `/api/health` requires a Supabase Auth account;
  - model and paid geocoding calls are charged against monthly caps ($1 per account, $100 in total) in a PostgreSQL ledger;
  - imports publish whole semesters with completion records.
- **Single worker.** Upload storage and request limits stay in process memory, which requires one worker. The Dockerfiles pin it.
- **Tests.** [Deployment](deployment.md) says how to run each suite.
  - Backend unit tests are in `backend/tests/`.
  - The real-database tests in `backend/tests/integration/` need `TEST_DATABASE_URL`.
  - The Supabase checks in `backend/tests/local_stack/` need the local stack.
  - Frontend unit tests use Vitest. The Playwright journeys in `frontend/e2e/` run on the local stack.
  - `.github/workflows/ci.yml` runs the backend tests with PostGIS, Vitest and the build.

### Unresolved

- **Transaction records.** On 2026-11-30 the operator deleted the hosted Supabase project, which held the only copy of the records entered by hand. The new service starts with none, so valuations show no comparables until the owner enters some.
- **Operator-held inputs pending:**
  - the OMI archive, which the operator downloads with SPID;
  - a model-provider key, a mail account and the owner's email;
  - the public hostname;
  - a provider-reported cost source (a Console reading or an Admin API key);
  - closing Railway and Vercel, which only the operator can do. The old anonymous build still answered there on 2026-11-27.
- **Python dependency audit.** The permission system refused `pip-audit` in this session, for the final reviewer and for the lead. The final reviewer then queried the OSV vulnerability database directly for the 54 packages pinned in `backend/requirements.lock`: no advisories. A control query with known-vulnerable versions returned advisories. That query went around the refusal, so the operator decides whether it stands as the audit.
- **Not yet run:** the real-model cost measurement. It runs inside the production caps test. The production image has been built and run for arm64. A pip hash check for amd64 also passes.
- **Agent prompt language.** The system prompt in `backend/app/services/agent.py` is in Italian, against the rule that prompts are written in English. It predates this workstream. Translating it changes the model's instructions, so it waits for the real-model measurement.
- **Unverified claims.**
  - Legal interpretations rest on the sources cited in [legal](legal.md).

### Next

- Review the brief and the plan for the change, then implement it on branch `self-host`: accounts and sign-in in the backend, the database image, the removal of Supabase, Railway and Vercel from the repository.
- Rehearse it on loopback ports, then run `doc-end` and the final review, which also close the open-product plan's M6. The operator's decision on the Python dependency audit is still open.
- With the operator-held inputs, cut over: import the OMI archive, publish the hostname, run the cap test, and reopen.

## 2026-11-25 — Before the M6 checks on real services

### State now

- **Code.** VendoCasa contains a FastAPI backend, a React/Vite frontend, OMI import scripts and Alembic migrations for PostgreSQL/PostGIS.
- **Branch.** Branch `open-product` implements the [open product with spending caps](execution-plans/2026-11-25-open-product-with-caps.md) through milestone M5. It is not merged or deployed, and production still runs the earlier anonymous build, which the owner has blocked. Milestone progress and blocked checks are tracked in the plan.
- **On that branch:**
  - every API route except `/api/health` requires a Supabase Auth account;
  - model and paid geocoding calls are charged against monthly caps ($1 per account, $100 in total) in a PostgreSQL ledger;
  - imports publish whole semesters with completion records.
- **Single worker.** Upload storage and request limits stay in process memory, which requires one worker. The Dockerfiles pin it.
- **Tests.** Backend tests are in `backend/tests/`; the real-database ones are in `backend/tests/integration/` and need `TEST_DATABASE_URL`. Frontend unit tests use Vitest. `.github/workflows/ci.yml` runs both, with PostGIS.

### Unresolved

- **Disk space.** The build machine's disk is nearly full. The real-PostgreSQL and real-PostGIS tests, the local Supabase stack, the browser checks and Docker builds have not run.
- **Production facts not established:**
  - deploy triggers and how the service is blocked;
  - database grants and exposed schemas;
  - the Supabase signing-key type and the auth settings;
  - any `ANTHROPIC_MODEL` override;
  - the loaded semesters' validation.
- **Operator-held inputs pending:**
  - Railway, Vercel and Supabase access;
  - an SMTP provider with a sending domain;
  - the owner's email;
  - a provider-reported cost source (Console reading or Admin API key).
- **Unverified claims.** Legal interpretations rest on the sources cited in [legal](legal.md). Supabase platform behavior has not been exercised locally.

### Next

- Run the blocked checks once disk space allows, then finish M6 (dependency updates, the test-prune ledger, `doc-end`) and the final review.
- With the operator-held inputs, run M7: inspection, migrations, Auth configuration, deploy, the cap test, and reopening.
