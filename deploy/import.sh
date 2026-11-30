#!/usr/bin/env bash
# Import a project's OMI archives, then validate what the database holds.
#
#   deploy/import.sh <vendocasa|vendocasa-rehearsal>
#
# The archives are the zip files in the project's OMI_ARCHIVES_DIR (compose.env;
# ~/vendocasa-data/omi by default). The Agenzia names them after the person who
# downloaded them, and the importer records the file's name, so a name that
# carries a tax code is refused: rename the file first. The semester is read
# from inside it.
#
# Refuses below IMPORT_FLOOR_GB (4) GiB of free disk, counted in bytes: an import
# writes the extracted archive, the tables and the write-ahead log. Records the
# free disk before and after. Take an on-change dump afterwards
# (deploy/backup.sh <project> on-change).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
project=${1:?usage: deploy/import.sh <vendocasa|vendocasa-rehearsal>}
settings="$HOME/.config/vendocasa/$project/compose.env"
floor_gb=${IMPORT_FLOOR_GB:-4}
archives=${OMI_ARCHIVES_DIR:-$(sed -n "s/^OMI_ARCHIVES_DIR='\(.*\)'$/\1/p" "$settings")}

free_bytes() { df -B1 --output=avail / | tail -1 | tr -dc '0-9'; }
gib() { awk -v b="$1" 'BEGIN { printf "%.2f GiB", b / 1073741824 }'; }

if [ -n "$(find "$archives" -maxdepth 1 -name '*.zip' -printf '%f\n' |
  grep -E '[A-Z]{6}[0-9]{2}[A-Z][0-9]{2}[A-Z][0-9]{3}[A-Z]' || true)" ]; then
  echo "import.sh: an archive's name carries a tax code; rename it first" >&2
  exit 5
fi
count=$(find "$archives" -maxdepth 1 -name '*.zip' | wc -l)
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
exit "$status"
