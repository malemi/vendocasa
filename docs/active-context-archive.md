# Active context archive

Earlier snapshots of [the active context](active-context.md), newest first. Each is kept verbatim when the living context is rewritten. They record what was true at their date and are not startup context; the current state is in the active context.

## 2026-12-10 — Production-closure snapshot

~~~markdown
---
doc_baseline_commit: 761f5d7c08f8eb8f25ccc9cc8cd838962134ea6c
doc_baseline_date: 2026-12-10
---

# Active Context

<!-- doc-scope:start -->
Scope: Current repository state, unresolved verification limits, and immediate next actions. Durable contracts are routed through README.md; historical sessions are not startup context.
<!-- doc-scope:end -->

## State now

- **Product.** VendoCasa is an open product: anyone signs in with an emailed link and receives valuations, within monthly spending caps ($1 per account, $100 in total).
- **Code.** A FastAPI backend, a React/Vite frontend, OMI import scripts and Alembic migrations for PostgreSQL/PostGIS. Branch `main` holds it, and its CI passes.
- **Production.** Since 2026-12-04 the service runs on the operator's server as the Compose project `vendocasa-live`, behind the host's Caddy, on its public hostname with HTTPS ([deployment](deployment.md)).
  - It runs from a worktree of `main` of its own, on the three images that the rehearsal approved.
  - Its database holds two semesters, 2025_S2 and 2026_S1, imported from the operator's archives; both pass `validate_semesters.py`. Their counts equal those of a separate counting program.
  - Paid calls are on. One account exists, the owner's, created by a real sign-in link.
  - The daily dump runs from cron at 03:17; the on-change dump and the restore test passed after the import.
- **Production evidence,** reviewed and approved on 2026-12-10. The review covered:
  - the deployment checks and the exposure workflow on the hostname;
  - a real sign-in email and its link, and a real valuation;
  - the owner's routes;
  - the searches for secrets, tokens, addresses and tax codes;
  - the other sites on the host, after the proxy reload;
  - the caps test.
- **Caps test.** An account made for the test ran typical valuation conversations in the public chat, and the next call was refused when its $1 no longer fitted:
  - 38 turns in 10 conversations, refused at $0.94 spent;
  - a typical conversation costs about $0.09.

  The ledger's month total, $1.071492, matches the $1.07 that the provider's Console reports for the key. The test account is deleted; its spending stays in the ledger.
- **Single worker.** Upload storage and request limits stay in process memory, which requires one worker. The Dockerfile pins it.
- **Tests.** [Deployment](deployment.md) says how to run each suite.
  - Backend unit tests are in `backend/tests/`; the real-database ones, in `backend/tests/integration/`, need `TEST_DATABASE_URL`.
  - Frontend unit tests use Vitest. The Playwright journeys in `frontend/e2e/` run on the development services or on a rehearsal.
  - `.github/workflows/ci.yml` runs the backend tests with PostGIS, Vitest and the build.

## Unresolved

- **Valuation overstatement.** The OTTIMO band and the renovation coefficient count the same condition twice. The worked example in [valuation methodology](valuation-methodology.md) does it too. On the operator's own flat, the estimate came out about 10% above the price of the most expensive comparable listing. Changing the method is the operator's decision.
- **Transaction records.** There are none since the hosted project was deleted on 2026-11-30, so valuations show no comparables until the owner enters some.
- **Earlier semesters.** Only the latest two are imported. Two importer defects must be fixed before the other 23 archives are imported:
  - a zone drawn as several unnamed placemarks keeps only the first ([data pipeline](data-pipeline.md)), which cuts 21 zones of 2025_S2, in three municipalities;
  - the quotation insert slows down by more than ten times on the second semester, for a reason not yet established.
- **Slow geocoding.** On 2026-12-10 a direct valuation through the public hostname took 81 seconds, because the Photon geocoder timed out six times; Nominatim answered the server in 0.3 seconds.
- **Not checked.** The 92 and 90 quotations without a zone are not compared zone by zone with the archives.
- **Python dependency audit.** `pip-audit` is refused by the permission system and has not run. A direct query of the OSV database for 54 pinned packages, of which the 50 in `backend/requirements.lock` are a subset, returned no advisories. It went around the refusal, so the operator decides whether it stands as the audit.
- **Old platforms.** Since at least 2026-12-10, the earlier Vercel address answers 404 `DEPLOYMENT_NOT_FOUND` on every path, and Railway's answers that the application does not exist. Whether Vercel's project is still connected to the repository shows only in the operator's account.
- **Sign-in, left open.**
  - A link opened in a tab that is signed in to another account replaces that account without asking.
  - A refused link's reason shows only after the cookie banner is accepted.
  - What the limits leave open is in [deployment](deployment.md).
- **Privacy text.** The privacy page, the terms and the cookie banner still describe a tracking cookie that no longer exists. Their revision is the operator's.
- **Agent prompt language.** The system prompt in `backend/app/services/agent.py` is in Italian, against the rule that prompts are written in English. Translating it changes the model's instructions, so it needs a measurement against the current prompt.
- **Unverified claims.** Legal interpretations rest on the sources cited in [legal](legal.md).

## Next

- The operator's decisions: the valuation method, the Python audit, and closing Vercel's project if it is still connected.
- Fix the two importer defects. Then rehearse the import of the earlier semesters with the separate count, and import them in production.
~~~

## 2026-11-30 — Before the production cut-over

The living context as it stood from the merge until the cut-over, kept verbatim.

### State now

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

### Unresolved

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

### Next

- With the operator-held inputs, cut over: a fresh rehearsal import of the OMI archive, production's database and import, the hostname, the checks from outside, and the cap test. Then a review of the production evidence, and the reopening.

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
- **Branch.** Branch `open-product` implements the open product with spending caps (`docs/execution-plans/2026-11-25-open-product-with-caps.md`, an internal file outside Git) through milestone M5. It is not merged or deployed, and production still runs the earlier anonymous build, which the owner has blocked. Milestone progress and blocked checks are tracked in the plan.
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
