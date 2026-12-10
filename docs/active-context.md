---
doc_baseline_commit: 761f5d7c08f8eb8f25ccc9cc8cd838962134ea6c
doc_baseline_date: 2026-12-10
---

# Active Context

<!-- doc-scope:start -->
Scope: Current repository state, unresolved verification limits, and immediate next actions. Durable contracts are routed through README.md; historical sessions are not startup context.
<!-- doc-scope:end -->

## State now

- **Product.** VendoCasa is open to anyone who signs in with an emailed link. Valuations use monthly spending caps of $1 per account and $100 overall.
- **Production.** The `vendocasa-live` Compose project runs from a separate worktree of `main` behind the host's Caddy and HTTPS. Paid calls are enabled. The owner is the only account. The regular backup runs at 03:17. See [deployment](deployment.md).
- **OMI data.** Production serves two complete semesters, 2025_S2 and 2026_S1. Their counts, including the 92 and 90 quotations without a perimeter, match a separate census of the source archives. All 21 repeated 2025_S2 zones match their source coverage. 2026_S1 is the default.
- **Importer.** The production image combines repeated placemarks into one zone and counts quotations without a perimeter without a nested zone lookup. The current backup passes the restore comparison, and the previous on-change dump remains available outside rotation. See [data pipeline](data-pipeline.md) and [deployment](deployment.md#backups).
- **Runtime.** Upload storage and request limits live in process memory, so the Dockerfile runs one worker. [Deployment](deployment.md#tests) describes the backend, PostGIS, frontend and browser checks.

## Unresolved

- **Earlier semesters.** All 23 archives pass isolated PostGIS rehearsal. Their 621,072 zones and 3,752,783 quotations match an independent census, including the quotations without a perimeter. They are not live. Production needs more free disk to hold the full tables, a new dump and its restore-test database.
- **Valuation overstatement.** The OTTIMO band and the renovation coefficient count condition twice, including in the [worked example](valuation-methodology.md). The operator owns the method decision.
- **Transaction records.** There are none. Valuations show no comparables until the owner enters some.
- **Slow geocoding.** Photon can time out repeatedly before falling back to Nominatim.
- **Python dependency audit.** `pip-audit` has not run. The separate OSV query for 54 pinned packages, including the 50 in `backend/requirements.lock`, returns no advisories in the retained audit evidence. The operator decides whether that evidence stands as the audit.
- **Old platforms.** The earlier Vercel address returns `DEPLOYMENT_NOT_FOUND`, and Railway reports that the application does not exist. Whether Vercel's project is still connected is only visible in the operator's account.
- **Sign-in.** Opening a link in a tab signed in to another account replaces that account. A refused link's reason only shows once the cookie banner is accepted. [Deployment](deployment.md) lists the limits that remain.
- **Privacy text.** The privacy page, terms and cookie banner still describe a tracking cookie that no longer exists. The operator owns their revision.
- **Agent prompt language.** The system prompt in `backend/app/services/agent.py` is in Italian. Translating it changes the model's instructions and needs a measurement against the current prompt.
- **Unverified claims.** Legal interpretations rest on the sources cited in [legal](legal.md).

## Next

- Provision about 24 GiB of free space on the shared database, work and backup filesystem before the live historical import and verified restore.
- The operator's decisions remain the valuation method, the Python audit and closing Vercel's project if it is still connected.
