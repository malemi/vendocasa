#!/usr/bin/env bash
# Import a project's OMI archives, then validate what the database holds.
#
#   deploy/import.sh <vendocasa-live|vendocasa-rehearsal>
#
# The archives are the files of the project's OMI_ARCHIVES_DIR (compose.env;
# ~/vendocasa-data/omi by default). Each must be called omi_<year>_<semester>.zip,
# such as omi_2026_1.zip. The Agenzia names its archives after the person who
# downloaded them, with the tax code, and the importer records the file's name, so
# any other name is refused: rename the file first. The semester that counts is
# the one inside it.
#
# Refuses below IMPORT_FLOOR_GB (4) GiB of free disk, counted in bytes: an import
# writes the extracted archive, the tables and the write-ahead log. Records the
# free disk before and after. Fails when any archive was not imported, or when the
# database holds no completion record of one of them, by its SHA-256. Take an
# on-change dump afterwards (deploy/backup.sh <project> on-change).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
project=${1:?usage: deploy/import.sh <vendocasa-live|vendocasa-rehearsal>}
settings="$HOME/.config/vendocasa/$project/compose.env"
floor_gb=${IMPORT_FLOOR_GB:-4}
archives=${OMI_ARCHIVES_DIR:-$(sed -n "s/^OMI_ARCHIVES_DIR='\(.*\)'$/\1/p" "$settings")}

free_bytes() { df -B1 --output=avail / | tail -1 | tr -dc '0-9'; }
gib() { awk -v b="$1" 'BEGIN { printf "%.2f GiB", b / 1073741824 }'; }

if [ "$(find "$archives" -mindepth 1 -maxdepth 1 | grep -vcE '/omi_[0-9]{4}_[12]\.zip$' || true)" != 0 ]; then
  echo "import.sh: a file in the archive folder is not called omi_<year>_<semester>.zip;" \
    "rename it first (its own name may carry a tax code, so it is not shown)" >&2
  exit 5
fi
count=$(find "$archives" -mindepth 1 -maxdepth 1 | wc -l)
if [ "$count" = 0 ]; then
  echo "import.sh: no archive in the folder" >&2
  exit 5
fi
free=$(free_bytes)
echo "import.sh: $count archives; free disk before: $(gib "$free")"
if [ "$free" -lt $((floor_gb * 1073741824)) ]; then
  echo "import.sh: refusing to import below ${floor_gb} GiB free" >&2
  exit 4
fi

status=0
"$here/compose.sh" "$project" run --rm -T import || status=$?
echo "import.sh: import exit $status; free disk after: $(gib "$(free_bytes)")"
"$here/compose.sh" "$project" run --rm --no-deps -T backend python -m scripts.validate_semesters || status=$?
for archive in "$archives"/omi_*.zip; do
  sha=$(sha256sum "$archive" | cut -d' ' -f1)
  recorded=$("$here/compose.sh" "$project" exec -T db psql -U postgres -d vendocasa -AtX -c \
    "SELECT semester FROM omi.semester_import WHERE status = 'complete' AND source LIKE '%sha256=$sha'")
  if [ -z "$recorded" ]; then
    echo "import.sh: $(basename "$archive") has no completion record: it was not imported" >&2
    status=1
  else
    echo "import.sh: $(basename "$archive") is recorded complete as $recorded"
  fi
done
exit "$status"
