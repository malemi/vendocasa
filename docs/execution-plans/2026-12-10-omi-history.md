---
status: blocked
---

# Reconcile OMI geometry and load the available history

## Approved scope and ownership

The OMI history brief owns the import, validation, and backup work. The lead owns the code, rehearsal, and deployment. The existing import modules, PostGIS publication contract and deployment scripts are the starting point. The valuation rules and all non-OMI production state stay out of scope.

## First milestone: correctness and throughput

1. Measure the unmodified importer on the two latest archives in an isolated PostGIS database. Time geometry collection, zone writes, quotation COPY and the count of quotations without zones separately. Establish which step regresses and why before choosing its fix.
2. Resolve and group perimeters by LinkZona across placemarks. Preserve polygon coverage and holes, discard redundant polygon copies, and union intersecting pieces without creating invalid or empty geometry. Keep metadata and diagnostic source filenames. Leave ordinary single placemarks on their current path unless evidence warrants changing it.
3. Remove the demonstrated throughput bottleneck. If the cause is per-row subtransactions, batch zone writes under bounded savepoints and isolate data errors in failing batches while keeping semester atomicity. If measurement points elsewhere, record the cause and review the specific fix before implementation. Do not mask failures or drop checks for speed.
4. Extend the existing real-PostGIS import tests for repeated placemarks, distinct geometry, holes, and rollback. Run the locked backend tests with PostGIS and repeat the import through the operator's entry point against copied or hard-linked, safely named archives. Independently validate geometry coverage and the exact missing-zone counts. The first integration review checks both fixes and the timings before any production change.

### Reviewed throughput diagnosis

The unmodified sequential run copies 157,612 and 157,672 quotation rows in 2.74 and 3.87 seconds, respectively. It spends 1.00 second counting missing perimeters in the first semester and exceeds 63 seconds in the same count in the second before the diagnostic cancellation. PostgreSQL's one-semester statistics estimate one row from each side for the new semester and give the anti-join an inner scan by semester, with LinkZona as a join filter. The reviewed fix aggregates a tagged union of the two inputs by LinkZona instead. This preserves quotation multiplicity without repeatedly visiting the zone table. Per-row diagnostics and semester transaction boundaries stay unchanged.

The independent KML review finds 21 repeated placemark zones across three municipalities in 2025_S2. Two have coverage missing from the first placemark alone. Coordinate sequences differ in a third zone without changing its coverage.

## Second milestone: rehearsal and production

1. Measure database growth, scratch space, WAL, the new dump and the second database needed for a restore test. Check free disk before each rehearsal or production batch. Rehearse all 25 archives in isolation, using bounded batches if one full rehearsal cannot fit. Compare keys or counts against a separate ZIP/CSV/KML read for each semester and verify quote-only zones and the latest complete semester. If production plus working and backup headroom cannot fit, do not start a production backfill.
2. Rehearse replacing the already recorded 2025_S2 semester using its reviewed transaction and original archive. An explicit single-semester CLI selection may expose that existing replacement path, without changing ordinary skip behavior. Confirm failed replacement leaves previous data current and successful replacement leaves other semesters untouched.
3. Build the candidate backend image on the existing deployment path, exercise it in rehearsal and record its image ID and the checks. Reconcile the durable docs with the verified candidate, run documentation review and obtain separate final approval for the exact artifact and release procedure before any live change.
4. When space permits, deploy the approved image without reloading the proxy or resetting the OMI schema. Replace the affected semester and import the earlier archives using the operator's archive folder and existing release worktree. Record the live archive and API readback, on-change backup and restore comparison. Reconcile live facts and finish the documentation closure before advancing the baseline. Keep private operational details and archive identities out of tracked documentation.

## Recovery

Every semester publishes in a transaction. Before rotating backups, preserve the immediately prior on-change dump by private hard link outside the rotation directory. Rehearse restoring it to scratch and retain the link until the replacement backup passes the restore comparison. Record completed batches; reruns skip completed semesters while leaving failed ones retryable. If a replacement fails, leave the prior complete semester current. If a released software regression requires restoring prior geometry, run the prior reviewed image as a one-off import job and call its existing import_semester() directly for the affected archive so the already-complete semester is replaced atomically. Rehearse that command on scratch before live use; the ordinary old import CLI skips completed semesters. If a production capacity check fails, leave production unchanged and record the missing capacity.

## Verified importer and single-semester release

- The backend suite passes 417 tests, including the PostGIS publication cases. CI passes on the released code revision.
- The exact release image imports both recent archives through the deployment wrapper. Counts and checksums match. The rollback rehearsal replaces only 2025_S2 with the prior image, then the candidate restores the coverage of all 21 repeated source zones.
- Production uses the reviewed image. The 2025_S2 replacement preserves the 2026_S1 completion record and matches the independent source coverage for all 21 zones. The fresh backup restores to the same counts in 10 tables, without sign-in links or sessions. The prior dump is preserved outside rotation.
- The historical backfill is a separate outstanding release. Production still serves only the two latest semesters. The full history and its backup and restore do not fit in the available disk space.

## Historical rehearsal and remaining capacity

The other 23 semesters pass isolated PostGIS rehearsal with the corrected importer, matching 621,072 zone rows and 3,752,783 quotations in the independent census. All 75,123 quotations without a perimeter and their zone keys match. The database sizes from the isolated batches total approximately 6.27 GiB before removing the repeated database overhead. Both recent semesters pass the exact-image rehearsal and remain live.

The only remaining production work is to add the historical semesters, verify their publication, and take and restore-test the new backup. Allow about 24 GiB of available disk space for live table growth, the old and new dump, the restore copy, scratch space, WAL and operating margin. The current disk cannot support that peak. The safely named archives are staged as private hard links without moving or copying the originals.
