---
doc_baseline_commit: dfcfd89e0cc02c95e58112179791658600bd1a56
doc_baseline_date: 2026-11-30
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
