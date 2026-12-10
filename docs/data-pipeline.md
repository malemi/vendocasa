# Data Pipeline

## Data Directory Layout

On the server, the operator's archives are in the project's archive folder, a private folder that Git never tracks and that the import service reads: `~/vendocasa-data/omi/` unless `deploy/make_secrets.py --archives <folder>` names another ([deployment](deployment.md#importing-omi-data)). In development, `DATA_DIR` names the folder (`./data`, relative to `backend/`, by default).

```
~/vendocasa-data/omi/
+-- omi_2026_1.zip         # Each zip contains:
+-- ...                    #   - 2 CSVs (VALORI + ZONE)
                           #   - ~7,900 KML files (one per municipality)
```

A folder may hold several semesters. For a semester not yet complete, the importer loads identical archives once and refuses conflicting ones. For a completed semester, the Python CLI skips the load. The deployment wrapper still checks that each input archive's checksum appears in a completion record.

## Zip File Naming

Convention from the Agenzia: `QIP[progressive]_[CodiceFiscale].zip`. The name carries the tax code of the person who downloaded the archive, and the importer writes the file's name into the completion record and the log. So the archive is renamed on arrival to `omi_<year>_<semester>.zip`, such as `omi_2026_1.zip`, and `deploy/import.sh` refuses any other name.

The importer reads the semester from an archive member's CSV name, not the archive's name. Either `QI_[YYYY][S]_VALORI.csv` or `QI_[YYYY][S]_ZONE.csv` supplies it, where YYYY is the year and S is 1 or 2.

## Import Flow

The unified import script (`backend/scripts/import_omi.py`) orchestrates the entire pipeline. On the server it runs in the `import` service, which reads the archives read-only and reaches only the database:

```bash
deploy/import.sh vendocasa-live             # imports, then validates what the database holds
deploy/backup.sh vendocasa-live on-change   # dumps the OMI data
```

In development, from the `backend/` directory:

```bash
.venv/bin/python -m scripts.import_omi           # reads DATA_DIR and DATABASE_URL from .env
.venv/bin/python -m scripts.import_omi --reset   # empty OMI zones, quotations and completion records first
.venv/bin/python -m scripts.validate_semesters   # read-only report on the loaded semesters
```

The script first brings the schema up to date with the Alembic migrations. `--reset` empties `omi.zones`, `omi.quotations` and `omi.semester_import` in one transaction. It never drops the schema, `omi.transactions` or anything in the `app` schema.

```
discover_and_import_all(DATA_DIR, DATABASE_URL)
    |
    +-- 1. Scan data dir for *.zip files
    |
    +-- 2. For each zip, read its file list and take the semester from a CSV name
    |       Pattern: QI_[YYYY][S]_VALORI.csv or QI_[YYYY][S]_ZONE.csv
    |       Result: "YYYY_S1" or "YYYY_S2"; an archive without one is a failure
    |
    +-- 3. Skip semesters recorded complete in omi.semester_import
    |       A semester found in several archives with different contents is not imported
    |
    +-- 4. Extract to a temporary directory and identify the files by pattern:
    |         *VALORI*.csv  -> quotation data
    |         *ZONE*.csv    -> zone descriptions
    |         *.kml         -> zone polygons
    |
    +-- 5. Parse, before touching the database:
    |       ZONE CSV -> lookup dict for KML -> LinkZona resolution
    |       KML polygons (3 formats, see below) -> one row per LinkZona with source files
    |       VALORI CSV -> cleaned COPY text
    |
    +-- 6. ONE transaction per semester:
    |       advisory lock on the semester
    |       delete the semester's zones, quotations and completion record
    |       insert the zones (each insert in a savepoint; any rejection fails the semester)
    |       COPY the quotations (any error fails the semester)
    |       write the completion record: counts, quotations without a zone, archive SHA-256
    |       A failure rolls everything back; the previous data stays current
    |
    +-- 7. Post-import: VACUUM ANALYZE
```

A failed semester is logged with its reason, and every rejected zone row with its file, zone and error. The script exits with status 1 when any semester failed, or when it could not tell an archive's semester.

## Completion records

`omi.semester_import` holds one row per complete semester. The API, the agent tools and `/api/semesters` use only these semesters, explicitly requested ones included.

Some zones in the quotation CSVs have no KML perimeter. Their unmatched quotations are legitimate and count toward `quotations_without_zone`. The importer groups the current semester's zone and quotation rows by LinkZona and counts every quotation in groups without a zone. The grouped scan does not depend on PostgreSQL having statistics for the new semester. A loaded semester passes when it has zones and quotations and every geometry is valid. Migration 0005 writes a record for any semester that was loaded before it, with the same test. `scripts/validate_semesters.py` prints the same report read-only, and exits with status 1 when the latest loaded semester fails.

## Semester Detection

From CSV filenames:
```python
# Pattern: QI_[YYYY][S]_VALORI.csv or QI_[YYYY][S]_ZONE.csv
# Example: QI_20242_VALORI.csv -> 2024, S2 -> "2024_S2"
match = re.search(r'(\d{4})([12])_(?:VALORI|ZONE)', filename, re.IGNORECASE)
semester = f"{match.group(1)}_S{match.group(2)}"
```

Note: The `RequestID` part can look like a year+semester (e.g. `20242`), but it IS the year+semester encoding. `20242` = year 2024, semester 2.

## CSV Cleaning Steps

1. **Skip title line** -- first line is descriptive text, not headers. Use `skiprows=1` with pandas
2. **Encoding fallback** -- try UTF-8 first, fall back to Latin-1 if decode fails (some older semesters use ISO-8859-1)
3. **Read as `dtype=str`** -- parse all columns as strings initially to avoid float coercion on integer codes
4. **Strip whitespace** -- every text column gets `.str.strip()`, in both CSVs
5. **Decimal separators** -- replace comma with period in numeric fields: `str.replace(",", ".")`
6. **Spurious quotes** -- `Zona_Descr` field has wrapping single quotes: strip them
7. **Empty trailing column** -- rows end with `;` creating an extra column; drop it
8. **NaN handling** -- some zones have purchase prices but no rent data; leave as NULL
9. **Stato_prev** -- convert `"P"` to boolean `True` -> `"t"` for COPY (anything else -> `"f"`)
10. **Property type code** -- use pandas `Int64` nullable integer to avoid `20.0` in COPY output
11. **Empty strings** -- replace with `None` so they serialize as `\N` (NULL) in COPY
12. **Tab/newline sanitization** -- replace embedded `\t`, `\n`, `\r` with spaces (would corrupt TSV format)
13. **LinkZona validation** -- must match `^[A-Z]{2}\d{8}$`; drop invalid rows with warning

## Quotation Bulk Loading (COPY Protocol)

The import uses PostgreSQL's `COPY FROM STDIN` protocol via psycopg3 for maximum throughput. This avoids the parameter limits of SQL INSERT (PostgreSQL's 65,535 parameter cap makes large multi-row INSERTs impossible for 150K+ rows).

Steps:
1. Delete any existing rows for the semester (safe re-import on retry)
2. Deduplicate DataFrame on UNIQUE key `(link_zona, semester, property_type_code, conservation_state)`
3. Serialize to TSV in a `StringIO` buffer with `\N` as NULL representation
4. Write the prepared text to PostgreSQL with one `cursor.copy("COPY ... FROM STDIN")`, inside the semester's transaction

```python
buf = io.StringIO()
output.to_csv(buf, sep="\t", header=False, index=False, na_rep="\\N")
copy_text = buf.getvalue()
with cursor.copy("COPY omi.quotations (...) FROM STDIN") as copy:
    copy.write(copy_text.encode("utf-8"))
```

## Three KML Formats

The KML structure changed across semesters. The import handles all 3 formats:

### Format 1: Direct LINKZONA (2010_S2, 2013_S2)

Older semesters have `LINKZONA` populated directly in `<Data>` elements. `CODCOM` and `CODZONA` may be absent.

```xml
<Data name="LINKZONA"><value>MI00000290</value></Data>
```

Resolution: use `LINKZONA` directly. Build a reverse index from the ZONE CSV (`link_zona -> zone_info`) to get metadata.

### Format 2: Filename + `<name>` tag (2014_S1)

This transitional semester has `LINKZONA` present but **empty**, and `CODCOM`/`CODZONA` are also missing. The zone code must be extracted from the Placemark `<name>` element.

```xml
<name>ALESSANDRIA - Zona OMI B01</name>
```

Resolution: extract Belfiore code from the KML filename (e.g. `A182.kml` -> `A182`) and zone code via regex `Zona\s+OMI\s+(\S+)`. Then look up `(belfiore_code, zone_code)` in the ZONE CSV.

### Format 3: CODCOM + CODZONA (2014_S2+)

Current format. `LINKZONA` is empty; `CODCOM` and `CODZONA` are populated.

```xml
<Data name="LINKZONA"><value></value></Data>
<Data name="CODCOM"><value>A089</value></Data>
<Data name="CODZONA"><value>R1</value></Data>
```

Resolution: look up `(CODCOM, CODZONA)` in the ZONE CSV to get `LinkZona`.

## KML Geometry Processing

Each KML Placemark contains one or more `<Polygon>` elements (possibly wrapped in `<MultiGeometry>`):

1. For each `<Polygon>`, the `outerBoundaryIs` ring is the shell and every `innerBoundaryIs` ring is a hole. Coordinates are `lng,lat,alt` triplets; rings are closed when needed.
2. Build one Shapely `Polygon(shell, holes)` per `<Polygon>`.
3. Combine the polygons of the placemark into a `MultiPolygon`.
4. Group placemarks by resolved LinkZona. Identical valid copies keep one geometry. For repeated placemarks with different or invalid geometry, repair the individual polygons and union their polygonal coverage. Holes stay empty unless another polygon covers them. A repeated zone with no polygonal coverage or a merge error is reported with its LinkZona and source KML files and rejects the semester.
5. On INSERT, wrap with PostGIS safety functions:
   ```sql
   ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_GeomFromText(:wkt, 4326)), 3))
   ```
   - `ST_MakeValid` fixes self-intersections and other topology errors
   - `ST_CollectionExtract(..., 3)` extracts only Polygon components (discards points/lines)
   - `ST_Multi` ensures the result is always a MultiPolygon (matches column type)

## KML Encoding Handling

Some KMLs (notably Bolzano/South Tyrol municipalities with German characters) contain non-UTF-8 bytes. The parser:

1. Reads the file as raw bytes
2. Attempts `etree.fromstring(raw_bytes)` (lxml auto-detects encoding)
3. On `XMLSyntaxError`, decodes as UTF-8 with `errors="replace"` and re-parses
4. A file that still cannot be parsed is logged and skipped

A placemark whose municipality and zone cannot be resolved to a valid LinkZona through the ZONE CSV adds to the aggregate `placemarks_skipped` count. A placemark with no code at all (no `LINKZONA`, `CODCOM` or `CODZONA`, and no zone in its name), or one without a usable polygon, is dropped without being counted. Neither skip stops a semester with otherwise acceptable data from being recorded complete. The completion record holds the number of zones stored.

## Zone Insert with Savepoints

The importer reports rows with failed geometry merges without sending them to PostgreSQL. Inside the semester's transaction, each other zone row is inserted in its own savepoint (`insert_zone_rows`). A failing insert is rolled back and recorded, so every rejected row is reported at once. Any rejection then fails and rolls back the whole semester.

## Idempotency

- **Semester check**: a semester is imported when it has no completion record.
- **Replacement**: the semester's existing zones, quotations and record are deleted in the same transaction that writes the new ones, so a retry never duplicates.
- **Duplicate zips**: an incomplete semester found in several archives is imported only when the archives are byte-identical (same SHA-256).

## Post-Import

After all semesters are loaded:
```sql
VACUUM ANALYZE omi.zones;
VACUUM ANALYZE omi.quotations;
```

This updates query planner statistics and reclaims dead tuple space.

## Storage requirements

The archive set from 2010_S2 through 2025_S1 contains 23 semesters, about 621,000 perimeters by zone and semester and 3.75 million quotation rows after deduplication. The import needs space for the extracted archive, stored tables and indexes, and the write-ahead log. Before a backfill, also budget for a new on-change dump alongside the existing dump and a second database for its restore test. The start-of-run disk floors in [deployment](deployment.md) do not estimate the growth of a backfill.

## Semiannual Update Workflow

Every 6 months when new OMI data is published:

1. Log in to the Agenzia delle Entrate portal with SPID, and download the new semester (see [data sources](data-sources.md))
2. Rename the zip file to `omi_<year>_<semester>.zip`, so that its name carries no tax code, and put it in the project's archive folder
3. Run `deploy/import.sh vendocasa-live`. It refuses below 4 GiB of free disk
4. The script imports semesters that have no completion record, and skips complete ones
5. The new semester becomes the latest complete one for valuations once its transaction commits
6. Run `deploy/backup.sh vendocasa-live on-change`
