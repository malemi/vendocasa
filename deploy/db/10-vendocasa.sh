#!/bin/bash
# Runs once, on an empty data directory, as the superuser (the official image's
# /docker-entrypoint-initdb.d). Creates the application's role and database:
# role vendocasa owns database vendocasa and is not a superuser. The PostGIS
# extension needs a superuser, so it is created here; migration 0001 then finds
# it present.
#
# APP_DB_PASSWORD comes from the db service's environment file
# (deploy/make_secrets.py) and reaches psql through the environment only.
set -euo pipefail

psql -v ON_ERROR_STOP=1 -X -q -U "$POSTGRES_USER" -d postgres <<'SQL'
\getenv app_password APP_DB_PASSWORD
CREATE ROLE vendocasa LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'app_password';
CREATE DATABASE vendocasa OWNER vendocasa;
\connect vendocasa
CREATE EXTENSION postgis;
SQL
