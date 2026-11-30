# Test audit: everything on this server, without Supabase

## Scope and source state

- **Workstream:** the execution plan `docs/execution-plans/2026-11-30-everything-on-this-server.md`, milestone E1, under the approved brief of the same date. Both are internal working documents, kept on disk and not published.
- **Scope:** the tests that Supabase's removal changes or ends: `backend/tests/test_auth.py`, `backend/tests/test_access.py`, `backend/tests/local_stack/`, the three integration fixtures, `backend/tests/e2e/`, `frontend/src/auth/signInErrors.test.ts` and `frontend/e2e/`. The other tests keep their decisions from [the open-product audit](2026-11-25-open-product.md).
- **Source state:** commit `e4fb608` on branch `self-host`. The backend collected 272 tests; 241 passed and 31 skipped without outside services. Vitest had 30 cases and Playwright 8 journeys.
- **Before-bytes:** the exact bytes of every file in `backend/tests/`, of the sign-in error test and of `frontend/e2e/` are in `/tmp/vendocasa-impl/E1/original-tests/`, with `SHA256SUMS`, the collected node IDs and `HEAD`. That path is temporary evidence.

## What changes

Supabase Auth issued signed tokens, and the backend verified them. The backend now issues opaque session tokens itself and looks them up in PostgreSQL. A signed token carried claims, and each claim could be wrong in its own way; a session token carries nothing, so it is either the key of a live session or it is not. The token-format cases therefore have no counterpart, and their guarantee becomes: no request passes without a live session.

Supabase's Data API exposed schemas to client roles. No Data API exists on this server, and the migrations name no client role.

## Decisions (recorded before the edits)

### `backend/tests/test_auth.py` (18 cases)

| Test | Decision | Where the guarantee goes |
|---|---|---|
| `test_valid_token_yields_its_account` | Rewrite | `test_a_live_session_yields_its_account`. The lower-casing of the address moves to the canonical form: `test_sign_in.py` and `integration/test_accounts.py` |
| `test_owner_is_the_configured_subject_only` | Rewrite | `test_the_owner_is_the_configured_address_only`: the owner is now an address. An empty configuration matches nobody, a case the old test did not have |
| `test_wrong_claims_are_refused`, expired | Transfer | `test_unknown_and_expired_sessions_are_refused`, and three lifetime cases on PostgreSQL |
| `test_wrong_claims_are_refused`, audience, issuer, anonymous and role (4) | Retire | No claim exists. The intent, that a credential issued for something else is refused, is the unknown-session case |
| `test_wrong_claims_are_refused`, empty email | Transfer | `test_the_database_refuses_an_address_that_is_not_normalized`: a session belongs to an account, whose address is never empty |
| `test_wrong_claims_are_refused`, disposable domain (2) | Rewrite | `test_a_session_of_a_disposable_address_is_refused` (2) |
| `test_wrong_signature_and_garbage_are_refused` | Transfer | `test_unknown_and_expired_sessions_are_refused` and `test_malformed_tokens_never_reach_the_database` |
| `test_missing_identity_configuration_refuses_with_503` | Transfer | `test_without_mail_configuration_nobody_can_ask_for_a_link` (3): no signing configuration exists any more, and the mail configuration is what sign-in needs |
| `test_unavailable_domain_list_fails_closed` | Keep, renamed | `test_an_unavailable_domain_list_refuses` |
| `test_domain_candidates_cover_parent_domains` | Keep | |
| `test_es256_token_verifies_against_jwks`, `test_unknown_key_id_refetches_at_most_once_a_minute`, `test_algorithm_comes_from_configuration_not_the_token` | Retire | No key, key set or algorithm exists |
| `test_a_failed_key_fetch_is_unavailable_never_invalid` | Transfer | `test_an_unavailable_session_store_refuses`: an outage of the store answers 503 and never calls a session invalid, so nobody is signed out by it |

### `backend/tests/test_access.py`

Keep the route matrix and every other test. Its credential defects change from seven to six: no token, wrong scheme, garbage, unknown session, expired session, disposable address. The audience and anonymous-user defects end with the claims; the unknown session is new. The signed-out session is `test_signing_out_ends_the_session_on_the_server`. The public routes gain the two sign-in routes.

### `backend/tests/local_stack/test_supabase_stack.py` (5 cases)

The module ends with the local stack.

| Test | Decision | Where the guarantee goes |
|---|---|---|
| `test_client_credentials_reach_no_migrated_object` | Retire | No Data API and no client role exist. That no HTTP path reaches the database is checked on the running deployment (`deploy/check_deployment.py`, the exposure probe), and the backend's role is not a superuser (the hardening read-back) |
| `test_a_disposable_address_cannot_register` | Transfer | `test_a_disposable_address_is_refused_and_sends_nothing`, and `test_a_domain_listed_after_the_request_is_refused_at_use_and_leaves_no_account` on PostgreSQL |
| `test_an_unconfirmed_sign_up_gets_no_session` | Transfer | `test_a_link_signs_in_once_and_creates_the_account`: no account exists before its mailbox used a link, the owner's included |
| `test_an_account_created_behind_the_hook_cannot_use_the_backend` | Transfer | `test_a_session_of_a_disposable_address_is_refused`, whose sessions do not come from the sign-in routes |
| `test_sign_in_emails_stop_at_the_rate_limit` | Transfer | Five limit cases on PostgreSQL, and the emails counted in the mail catcher by `deploy/check_deployment.py` |

### Fixtures and harness

- The three integration fixtures lose the client roles (`backend/sql/client_roles.sql` goes) and otherwise stay.
- `backend/tests/e2e/`: the owner needs no seeding, because an account appears when its address signs in. The journeys sign in through the mail catcher for every account, the owner's included; the admin API that made test sessions is gone.

### `frontend/src/auth/signInErrors.test.ts` (4 cases)

The module ends: the backend's refusals carry their Italian messages.

| Case | Where the guarantee goes |
|---|---|
| the disposable-address refusal, the sign-in rate limit, an invalid address | `session.test.ts`, "shows the Italian refusal" (4 cases), and the route tests of `test_sign_in.py` |
| provider text is never shown | `refusals.test.ts`, "never shows raw validation errors or unknown bodies", which the sign-in panel now uses |

### `frontend/e2e/journeys.e2e.ts` (8 journeys)

Keep all eight. The first now opens the emailed link in a tab that already shows the site, and the sign-out one replays the signed-out session's token, which the API refuses. Four are new: a used or altered link explains itself and offers a new one, also in the tab that used it; a link that could not be exchanged works when it is opened again and is used once; another account's link, opened in a signed-in tab, starts that account's own conversation; and the last checks what every page of the run requested, none from another origin.

## New tests

Each is kept for a rule of the plan or of the milestone review. The rule-removal runs below show, for each of 74 rules, that at least one test fails without it; they stop at the first failing test, so they do not show that a rule has only one.

- `test_sign_in.py`: the routes, their order and their limits per client address, with the store and the mailer replaced; malformed bodies, which are neither echoed nor logged.
- `test_mailer.py`: a real SMTP conversation with a small test server (`smtp_sink.py`), TLS included, and what each answer of the server means.
- `test_main.py`: three cases for the startup checks, the sweep's schedule and the documented defaults.
- `integration/test_accounts.py`: links, email limits and sessions on real PostgreSQL, as the application's own role.
- `test_quotation_csv.py`: padded values in the two OMI files.
- `integration/test_import_publication.py`: one case, from the deployment's review: an archive whose semester cannot be read is a failure, also when every readable semester is complete.
- `test_refresh_domains.py`: three cases, from the documentation's review: the list of disposable domains can be refreshed on the server, whose image is read-only, with `--table-only`. On the script before it, that mode does not exist.
- `session.test.ts`: the session on the device and the link in the address bar.

`conftest.py` now points the application's own engine at nothing. Before, the periodic jobs that every test of the app starts ran on the developer's database when one was listening.

## Evidence

Logs are in `/tmp/vendocasa-impl/E1/`. The database is the server deployment's own image (`deploy/db.Dockerfile`: PostgreSQL 17.12 with PostGIS 3.7), run with a read-only root and no capabilities, and the tests connect as the application's role, which is not a superuser.

- **Backend.** 413 collected. Without a database, 355 pass and 58 skip (`backend-without-db.log`). With the database, 413 pass and none skips (`backend-with-db.log`). Both logs are the ones in `/tmp/vendocasa-impl/E3/`; E1's had 409 and E2's 410.
- **Frontend.** Vitest: 46 pass (`vitest.log`). `tsc` and the build pass (`build.log`). `npm audit`: 0 advisories (`npm-audit.log`).
- **Browser journeys** on the development stack of `docker-compose.yml`: 12 pass (`playwright-dev-stack.log`). One of them observes every request of the run: none goes to another origin. The built files name other origins (license and documentation URLs inside the libraries, a link to GitHub, the SVG namespace), and load nothing from them.
- **Rules removed one at a time** (`mutations.py`, `mutations.log`): each of 70 rules is disabled in a copy of the backend, and the tests named for it must fail. All 70 are caught. Four more rules, and the six of the 70 that the second round's notes touch, are in `mutations-notes.log`, all caught. They are the rules of the accounts, the mailer, the routes, the middleware and the startup checks; the frontend's are in the journeys.
- **Failing first.**
  - `test_quotation_csv.py` on the importer of `036641a`: both cases fail (`importer-on-unfixed-code.log`). Under the locked pandas 3.1.1 text columns are not of type `object`, so nothing was stripped, and a row with a padded `LinkZona` was dropped with a warning.
  - The unreadable-archive case on the importer of `877cce8` fails (`/tmp/vendocasa-impl/E2/importer-unreadable-before.log`): the import ended with status 0.
  - The first journey without the `hashchange` listener fails: the emailed link, opened in a tab that already shows the site, was ignored (`journey-without-hashchange.log`). The prototype of E1 had that defect.
  - The journey of used and altered links on the hook of `50eadd9` fails: a used link opened again in the same tab was answered from memory, with no reason shown (`journeys-on-50eadd9-hook.log`).
- **Milestone review, round 1.** REVISE, with five blocking findings on `50eadd9`: an encoded word in an accepted address changed the message's To header; a malformed body could reach the log; a link's use held a database connection while it waited for another; settled link exchanges were reused; and sign-out shared the other routes' limit. Each is fixed with a test that fails without the fix (the rules above, and the journeys).
- **Milestone review, round 2.** APPROVED on `7718d16`, with eight notes; the ones on this code are applied, with tests (the canonical sender, the Italian refusals of values that are too long, the sign-out quota, a message that cannot be written, the exact loopback origin, and another account's link opened in a signed-in tab).
- **No address in the database's log.** The constraint tests make PostgreSQL refuse four rows; its log, with `log_error_verbosity=terse`, names no address.
- **Dependencies.** Both Python locks lose exactly `pyjwt`, `cryptography`, `cffi` and `pycparser`, and gain and move nothing: 50 packages remain of the 54. The npm lock loses the seven `@supabase` packages and `iceberg-js`, gains the two font packages, and moves nothing.
- **Search.** `supabase`, `gotrue`, `railway` and `vercel`, whatever their case, appear in none of E1's paths, except in entries of the disposable-domain list that contain one of the words.

## Accounting

Of the 272 node IDs collected before, 52 end: 17 of the 18 in `test_auth.py`, the 5 of `test_supabase_stack.py`, and 30 of the route matrix (the audience and anonymous-user defects on 15 routes). 220 stay unchanged, and 193 are new. The matrix now has 96 cases: 16 protected routes, sign-out included, times 6 defects.

Four guarantees are lost on purpose, all of contracts that no longer exist: the claim cases (audience, issuer, anonymous, role), the signing-key cases, the client-role privileges, and the missing signing configuration. Every other one has its new home above.
