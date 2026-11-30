#!/usr/bin/env bash
# Dumps of a VendoCasa project's database, and their restore test.
#
#   deploy/backup.sh <project> daily        schemas app and omi, without the rows of
#                                           omi.zones, omi.quotations and
#                                           omi.semester_import; kept 14 days
#   deploy/backup.sh <project> on-change    the rows of omi.zones, omi.quotations and
#                                           omi.semester_import, after each import;
#                                           the previous ones go once this one succeeds
#   deploy/backup.sh <project> restore-test rebuild a scratch database from the
#                                           latest of each, and compare every
#                                           table's row count
#
# No dump carries the rows of app.sign_in_link and app.session: a restore must
# not revive a session that was signed out. Users sign in again after one.
#
# pg_dump runs inside the db container, through its local socket, and the dump
# reaches the host through standard output. Dumps go to BACKUP_DIR/<project>
# (~/backups/vendocasa by default), mode 0600; they hold account addresses, so
# a copy elsewhere must be encrypted. A dump and the restore test refuse to
# start below BACKUP_FLOOR_GB (3) GiB of free disk, and exit with 4. A dump that
# fails leaves no file, keeps every earlier dump, and exits with 5.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
project=${1:?usage: deploy/backup.sh <project> daily|on-change|restore-test}
mode=${2:?usage: deploy/backup.sh <project> daily|on-change|restore-test}
dir="${BACKUP_DIR:-$HOME/backups/vendocasa}/$project"
floor_gb=${BACKUP_FLOOR_GB:-3}
umask 077
mkdir -p "$dir"

compose() { "$here/compose.sh" "$project" "$@"; }
# In bytes: `df -BG` rounds up, and would pass the floor with up to 1 GiB less.
free_bytes() { df -B1 --output=avail "$dir" | tail -1 | tr -dc '0-9'; }
gib() { awk -v b="$1" 'BEGIN { printf "%.2f GiB", b / 1073741824 }'; }
log() { echo "backup.sh $(date -u +%FT%TZ) $project $mode: $*" >&2; }

count_sql="SELECT table_schema || '.' || table_name, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text FROM information_schema.tables WHERE table_schema IN ('app', 'omi') AND table_type = 'BASE TABLE' AND table_name NOT IN ('sign_in_link', 'session') ORDER BY 1"

# Writes one dump and leaves its path in `target`. Call it as a command, never
# inside $(...): bash ignores `set -e` there, and `exit` would end only the
# subshell, so a failed dump would go on to delete the good ones.
target=
dump() {
  local kind=$1 free stamp partial
  shift
  free=$(free_bytes)
  if [ "$free" -lt $((floor_gb * 1073741824)) ]; then
    log "refusing: $(gib "$free") free, below the ${floor_gb} GiB floor"
    exit 4
  fi
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  target="$dir/$kind-$stamp.dump"
  partial="$dir/.$kind-$stamp.partial"
  if ! compose exec -T db pg_dump -U postgres -d vendocasa -Fc "$@" > "$partial" || [ ! -s "$partial" ]; then
    rm -f "$partial"
    log "the dump failed; every earlier dump is kept"
    exit 5
  fi
  mv "$partial" "$target"
  log "wrote $(basename "$target"), $(du -h "$target" | cut -f1); free disk $(gib "$free") before"
}

# The latest dump of a kind, or nothing.
latest() { find "$dir" -maxdepth 1 -name "$1-*.dump" | sort | tail -1; }

case "$mode" in
  daily)
    dump daily --schema=app --schema=omi \
      --exclude-table-data=omi.zones --exclude-table-data=omi.quotations \
      --exclude-table-data=omi.semester_import \
      --exclude-table-data=app.sign_in_link --exclude-table-data=app.session
    # 14 days, less an hour: the run of the fourteenth day removes the dump, also when it
    # starts some seconds earlier in the day than the run that wrote it.
    find "$dir" -maxdepth 1 -name 'daily-*.dump' -mmin +$((14 * 1440 - 60)) -print -delete | sed 's/^/removed /'
    ;;
  on-change)
    dump on-change --data-only --table=omi.zones --table=omi.quotations --table=omi.semester_import
    find "$dir" -maxdepth 1 -name 'on-change-*.dump' ! -path "$target" -print -delete | sed 's/^/removed /'
    ;;
  restore-test)
    free=$(free_bytes)
    if [ "$free" -lt $((floor_gb * 1073741824)) ]; then
      log "refusing: $(gib "$free") free, below the ${floor_gb} GiB floor"
      exit 4
    fi
    daily=$(latest daily)
    change=$(latest on-change)
    if [ -z "$daily" ] || [ -z "$change" ]; then
      log "needs one daily and one on-change dump in $dir"
      exit 2
    fi
    # The same image and init as production: role vendocasa, its database and PostGIS.
    image=$(compose images -q db | head -1)
    scratch="vendocasa-restore-test-$$"
    log "restoring $(basename "$daily") and $(basename "$change") into $scratch"
    # Blank labels: the image's would make it look like a container of the project.
    docker run -d --rm --name "$scratch" --network none --read-only --cap-drop ALL \
      --label com.docker.compose.project= --label com.docker.compose.service= \
      --security-opt no-new-privileges:true --tmpfs /tmp \
      --tmpfs /var/run/postgresql:uid=999,gid=999,mode=2775 --shm-size 256m --memory 1g \
      -e POSTGRES_PASSWORD=restore-test -e APP_DB_PASSWORD=restore-test "$image" > /dev/null
    trap 'docker stop "$scratch" > /dev/null 2>&1 || true' EXIT
    for _ in $(seq 1 60); do
      if docker exec "$scratch" pg_isready -q -h 127.0.0.1 -U vendocasa -d vendocasa; then break; fi
      sleep 2
    done
    docker exec -i "$scratch" pg_restore -U postgres -d vendocasa --exit-on-error < "$daily"
    docker exec -i "$scratch" pg_restore -U postgres -d vendocasa --data-only --exit-on-error < "$change"
    compose exec -T db psql -U postgres -d vendocasa -AtX -F ' ' -c "$count_sql" > "$dir/.counts-production"
    docker exec "$scratch" psql -U postgres -d vendocasa -AtX -F ' ' -c "$count_sql" > "$dir/.counts-restored"
    live=$(docker exec "$scratch" psql -U postgres -d vendocasa -AtX \
      -c "SELECT (SELECT count(*) FROM app.session) + (SELECT count(*) FROM app.sign_in_link)")
    if [ "$live" != 0 ]; then
      log "the restored database holds $live links or sessions; it must hold none"
      exit 1
    fi
    if diff -u "$dir/.counts-production" "$dir/.counts-restored"; then
      log "row counts equal in $(wc -l < "$dir/.counts-restored") tables; no link and no session restored"
      sed 's/^/  /' "$dir/.counts-restored"
      rm -f "$dir/.counts-production" "$dir/.counts-restored"
    else
      log "row counts differ"
      exit 1
    fi
    ;;
  *)
    echo "backup.sh: unknown mode $mode" >&2
    exit 2
    ;;
esac
