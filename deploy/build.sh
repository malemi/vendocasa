#!/usr/bin/env bash
# Build one of a project's images on Docker's default builder, or reuse an image
# that was built from the same inputs.
#
#   deploy/build.sh <vendocasa-live|vendocasa-rehearsal> <backend|web|db> [--rebuild|--reuse-only]
#
# Images carry no project value, so both projects share them. Each is tagged
# vendocasa-<target>:<commit>, the commit it was built from. When the worktree is
# clean and an existing clean image's commit has the same inputs as HEAD
# (`git diff --quiet`), that image is reused and nothing is built: production
# then runs the bytes the rehearsal ran, whose Debian packages are not pinned.
# --rebuild builds anyway, after removing the superseded images that no
# container uses; --reuse-only never builds, and exits with 5 when nothing can be
# reused. A tag gains "-dirty" when the worktree has changes, and such an image
# is never reused.
#
# Records the commit, `git status --porcelain`, the free disk and the cache of
# the builder selected on this server (xplat, another project's) before and
# after, and writes the tag into the project's compose.env. A build refuses
# below BUILD_FLOOR_GB (5) GiB of free disk, counted in bytes.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/.." && pwd)
usage="usage: deploy/build.sh <project> <backend|web|db> [--rebuild|--reuse-only]"
project=${1:?$usage}
target=${2:?$usage}
mode=${3:-}
case "$mode" in "" | --rebuild | --reuse-only) ;; *) echo "$usage" >&2; exit 2 ;; esac
settings="$HOME/.config/vendocasa/$project/compose.env"
floor_gb=${BUILD_FLOOR_GB:-5}

case "$target" in
  backend)
    key=BACKEND_TAG
    inputs=(Dockerfile .dockerignore backend/app backend/migrations backend/scripts backend/data
      backend/alembic.ini backend/requirements.lock)
    ;;
  web)
    key=WEB_TAG
    inputs=(.dockerignore deploy/web.Dockerfile deploy/gateway.Caddyfile frontend/src frontend/public
      frontend/index.html frontend/package.json frontend/package-lock.json frontend/tsconfig.json
      frontend/vite.config.ts)
    ;;
  db)
    key=DB_TAG
    inputs=(.dockerignore deploy/db.Dockerfile deploy/db)
    ;;
  *) echo "build.sh: unknown target $target" >&2; exit 2 ;;
esac
image="vendocasa-$target"

free_bytes() { df -B1 --output=avail / | tail -1 | tr -dc '0-9'; }
gib() { awk -v b="$1" 'BEGIN { printf "%.2f GiB", b / 1073741824 }'; }
xplat_cache() { docker buildx du --builder xplat 2>/dev/null | awk '/^Total:/ {print $2}'; }

set_tag() {
  local tag=$1 tmp
  tmp=$(mktemp "$settings.XXXXXX")
  grep -v "^$key=" "$settings" > "$tmp" || true
  echo "$key='$tag'" >> "$tmp"
  chmod 600 "$tmp"
  mv "$tmp" "$settings"
}

commit=$(git -C "$repo" rev-parse --short=12 HEAD)
porcelain=$(git -C "$repo" status --porcelain)
echo "build.sh: project=$project target=$target commit=$commit"
if [ -n "$porcelain" ]; then
  echo "build.sh: worktree has changes:"
  echo "$porcelain"
  suffix=-dirty
else
  echo "build.sh: worktree clean"
  suffix=
fi
tag="$commit$suffix"

if [ -z "$suffix" ] && [ "$mode" != --rebuild ]; then
  for existing in $(docker images "$image" --format '{{.Tag}}' | grep -v -- '-dirty$' || true); do
    if git -C "$repo" cat-file -e "$existing^{commit}" 2>/dev/null &&
      git -C "$repo" diff --quiet "$existing" HEAD -- "${inputs[@]}"; then
      set_tag "$existing"
      echo "build.sh: reusing $image:$existing: its inputs equal HEAD's"
      exit 0
    fi
  done
fi
if [ "$mode" = --reuse-only ]; then
  echo "build.sh: no $image image has HEAD's inputs, and --reuse-only does not build" >&2
  exit 5
fi
if [ "$mode" = --rebuild ]; then
  for existing in $(docker images "$image" --format '{{.Tag}}'); do
    [ "$existing" = "$tag" ] && continue
    if docker image rm "$image:$existing" > /dev/null 2>&1; then
      echo "build.sh: removed superseded $image:$existing"
    else
      echo "build.sh: kept $image:$existing, which a container uses"
    fi
  done
fi

free=$(free_bytes)
echo "build.sh: free disk before: $(gib "$free"); xplat cache before: $(xplat_cache)"
if [ "$free" -lt $((floor_gb * 1073741824)) ]; then
  echo "build.sh: refusing to build below ${floor_gb} GiB free" >&2
  exit 3
fi

set_tag "$tag"
VENDOCASA_BUILD=1 "$here/compose.sh" "$project" build "$target"

echo "build.sh: built $image:$tag, $(docker images "$image:$tag" --format '{{.Size}}')"
echo "build.sh: free disk after: $(gib "$(free_bytes)"); xplat cache after: $(xplat_cache)"
