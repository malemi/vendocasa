# The backend image (deploy/compose.yaml). Build context: the repository root.
# The base is the multi-platform index digest of python:3.12-slim.
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

WORKDIR /app
COPY backend/requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY backend/app/ app/
# Migrations, validation, imports and the account commands run from this image
# as one-off containers.
COPY backend/alembic.ini .
COPY backend/migrations/ migrations/
COPY backend/scripts/ scripts/
COPY backend/data/disposable_domains.txt data/disposable_domains.txt

# An unprivileged user; the files above stay owned by root and read-only to it.
RUN useradd --system --uid 10001 --no-create-home --home-dir /tmp vendocasa
USER 10001:10001
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1

# One worker: the upload store and the request limits live in process memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
