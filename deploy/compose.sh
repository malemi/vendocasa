#!/usr/bin/env bash
# Run docker compose for one VendoCasa project, with its files and settings.
#
#   deploy/compose.sh vendocasa-live <compose arguments...>       production
#   deploy/compose.sh vendocasa-rehearsal <compose arguments...>  loopback rehearsal
#   VENDOCASA_HARNESS=1 deploy/compose.sh vendocasa-rehearsal ...  rehearsal backend
#                                                                  for the browser journeys
#
# Production's project is not called vendocasa: a plain `docker compose` in a
# directory of that name would address it. The project's settings come from
# ~/.config/vendocasa/<project>/compose.env, written by deploy/make_secrets.py.
# Builds use Docker's default builder: the builder selected on this server
# belongs to another project.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
project=${1:?usage: deploy/compose.sh <vendocasa-live|vendocasa-rehearsal> <compose arguments...>}
shift
case "$project" in
  vendocasa-live | vendocasa-rehearsal) ;;
  *) echo "compose.sh: unknown project $project" >&2; exit 2 ;;
esac

settings="$HOME/.config/vendocasa/$project/compose.env"
if [ ! -f "$settings" ]; then
  echo "compose.sh: $settings is missing; run deploy/make_secrets.py first" >&2
  exit 2
fi

files=(-f "$here/compose.yaml")
if [ "$project" = vendocasa-rehearsal ]; then
  files+=(-f "$here/compose.rehearsal.yaml")
  if [ "${VENDOCASA_HARNESS:-0}" = 1 ]; then
    files+=(-f "$here/compose.harness.yaml")
  fi
elif [ "${VENDOCASA_HARNESS:-0}" = 1 ]; then
  echo "compose.sh: the journeys' harness never runs in production" >&2
  exit 2
fi

# Images are built only through deploy/build.sh, which checks the free disk and
# tags them with the commit they come from. Nothing else can build one: only
# build.sh adds the file that says how, and a missing image fails (pull_policy
# in compose.yaml). New bytes under a tag that names another commit, such as the
# rehearsed backend's, would otherwise reach production unnoticed.
if [ "${VENDOCASA_BUILD:-0}" = 1 ]; then
  files+=(-f "$here/compose.build.yaml")
else
  for arg in "$@"; do
    case "$arg" in
      build | --build | --build=*)
        echo "compose.sh: build images with deploy/build.sh, not with compose $arg" >&2
        exit 2
        ;;
    esac
  done
fi

export BUILDX_BUILDER=default
exec docker compose -p "$project" --env-file "$settings" "${files[@]}" "$@"
