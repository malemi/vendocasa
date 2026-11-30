#!/usr/bin/env bash
# Read back a VendoCasa project's running containers, without secrets.
#
#   deploy/readback.sh <vendocasa-live|vendocasa-rehearsal>
#
# For each container, only named `docker inspect` fields: image and its ID (the
# one it runs, and the one its tag names now, which must be the same), user, read-only
# root, capabilities, security options, memory and process limits, log
# driver and caps, networks and published ports. Never the environment, which
# holds the secrets. Then the attributes of the database's login roles, its
# owner, extensions and log verbosity; the backend's effective settings, through
# an allow-list that names no secret; and Docker's raw-table rules for the
# project's published ports, which drop packets that arrive for them on any
# interface other than loopback.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
project=${1:?usage: deploy/readback.sh <project>}
# The last filter leaves out other containers of these images, which carry the
# labels of the Compose project that built them.
containers=$(docker ps -q --filter "label=com.docker.compose.project=$project" \
  --filter "label=com.docker.compose.oneoff=False" | sort)
if [ -z "$containers" ]; then
  echo "readback.sh: no running container in project $project" >&2
  exit 2
fi

format='{{.Name}}
  image={{.Config.Image}} id={{.Image}}
  user={{.Config.User}} read_only={{.HostConfig.ReadonlyRootfs}} cap_drop={{json .HostConfig.CapDrop}} cap_add={{json .HostConfig.CapAdd}}
  security_opt={{json .HostConfig.SecurityOpt}} memory={{.HostConfig.Memory}} pids_limit={{.HostConfig.PidsLimit}} network_mode={{.HostConfig.NetworkMode}}
  log={{.HostConfig.LogConfig.Type}} {{json .HostConfig.LogConfig.Config}}
  networks={{range $name, $net := .NetworkSettings.Networks}}{{$name}}({{$net.IPAddress}}) {{end}}
  ports={{json .HostConfig.PortBindings}}'
status=0
for id in $containers; do
  docker inspect --format "$format" "$id"
  running=$(docker inspect --format '{{.Image}}' "$id")
  image=$(docker inspect --format '{{.Config.Image}}' "$id")
  if [ "$(docker image inspect --format '{{.Id}}' "$image" 2>/dev/null)" != "$running" ]; then
    echo "  MISMATCH: $image now names another image"
    status=1
  fi
done

echo
echo "edge network:"
docker network inspect "${project}_edge" --format '  {{.Name}} internal={{.Internal}} {{range .IPAM.Config}}subnet={{.Subnet}} gateway={{.Gateway}}{{end}}'
docker network inspect "${project}_data" --format '  {{.Name}} internal={{.Internal}}'

echo
echo "database login roles (superuser, createrole, createdb, replication, bypassrls):"
"$here/compose.sh" "$project" exec -T db psql -U postgres -d vendocasa -AtX -F ' ' -c \
  "SELECT rolname, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls FROM pg_roles WHERE rolcanlogin ORDER BY 1" | sed 's/^/  /'
echo "database owner, extensions and log verbosity (terse: no row, so no address, in the log):"
"$here/compose.sh" "$project" exec -T db psql -U postgres -d vendocasa -AtX -F ' ' -c \
  "SELECT 'owner', pg_get_userbyid(datdba) FROM pg_database WHERE datname = 'vendocasa' UNION ALL SELECT extname, extversion FROM pg_extension UNION ALL SELECT name, setting FROM pg_settings WHERE name = 'log_error_verbosity'" | sed 's/^/  /'

echo
echo "backend settings (allow-listed, non-secret):"
"$here/compose.sh" "$project" exec -T backend python -c '
from app.config import settings
for name in ("public_url", "smtp_host", "smtp_port", "smtp_security", "smtp_sender", "cors_origins",
             "sign_in_link_minutes", "session_idle_days", "session_max_days", "sign_in_emails_per_hour",
             "sign_in_emails_per_address_per_hour", "sign_in_email_interval_seconds",
             "sign_in_requests_per_ip_per_hour", "sign_in_attempts_per_ip", "rate_limit_per_minute",
             "rate_limit_per_day", "rate_limit_global_daily_model_calls", "route_requests_per_minute",
             "account_monthly_cap_usd", "global_monthly_cap_usd", "anthropic_model", "anthropic_base_url",
             "enable_api_docs"):
    print(f"  {name}={getattr(settings, name)}")
for name in ("owner_email", "smtp_user", "smtp_password", "anthropic_api_key", "google_geocoding_api_key"):
    print(f"  {name}: {'"'"'set'"'"' if getattr(settings, name) else '"'"'empty'"'"'}")
'

echo
echo "raw-table rules for published loopback ports:"
ports=$(for id in $containers; do docker port "$id"; done | sed -n 's/.*127\.0\.0\.1:\([0-9]*\)$/\1/p' | sort -u)
if [ -n "$ports" ]; then
  pattern=$(echo "$ports" | paste -sd'|')
  sudo -n iptables -t raw -S PREROUTING | grep -E -- "--dport ($pattern)( |$)" | sed 's/^/  /' || echo "  none found"
fi
echo
echo "published ports:"
for id in $containers; do docker port "$id" | sed "s|^|  $(docker inspect --format '{{.Name}}' "$id") |"; done
exit "$status"
