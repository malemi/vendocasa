# PostgreSQL 17 with PostGIS, from the official PostgreSQL image and
# PostgreSQL's own package repository, which the image configures. The official
# PostGIS image has no arm64 build. Build context: the repository root.
FROM postgres:17-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-17-postgis-3 && rm -rf /var/lib/apt/lists/*
COPY --chmod=755 deploy/db/10-vendocasa.sh /docker-entrypoint-initdb.d/10-vendocasa.sh
# The container runs as the image's own unprivileged user, with no capability.
USER postgres
# terse: on a failed constraint the server would otherwise log the whole row,
# account addresses included.
CMD ["postgres", "-c", "log_error_verbosity=terse"]
