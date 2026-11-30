# VendoCasa

Valuations of Italian homes from official data: the OMI quotations (Osservatorio del Mercato Immobiliare) of the Agenzia delle Entrate. A conversational assistant finds the property's OMI zone, reads the price range per square metre, and corrects it for the details the owner gives.

The service is free. Anyone can sign in with a link sent by email; each account may use up to $1 of the assistant a month.

## Features

- **Valuation in conversation**: address, surface and details in Italian, answered with the zone's price range, an estimate and the reasons behind it
- **Official data**: OMI quotations and zone perimeters for the whole country, one semester at a time
- **Comparable sales**: declared transaction values that the owner of the service enters by hand
- **Attachments**: cadastral documents and photos, kept in memory for at most 30 minutes
- **Spending caps**: per account and in total, per calendar month

## Tech stack

- **Backend:** Python 3.12 / FastAPI / SQLAlchemy + psycopg 3
- **Frontend:** React (Vite) + TypeScript + Tailwind CSS
- **Database:** PostgreSQL + PostGIS
- **Assistant:** Anthropic Claude
- **Geocoding:** Photon, then Nominatim, then optionally Google

## Quick start

```bash
# 1. The database and a mail catcher for the sign-in links (http://127.0.0.1:8025)
docker compose up -d

# 2. The backend
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-dev.lock
cp .env.example .env      # set DATABASE_URL and ANTHROPIC_API_KEY
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload

# 3. The frontend, in another terminal
cd frontend && npm ci && npm run dev     # http://localhost:5173

# 4. The OMI data, from the archives in DATA_DIR
cd backend && .venv/bin/python -m scripts.import_omi
```

## Data

The OMI archives are downloaded by hand from the Agenzia delle Entrate, with SPID, and stay outside the repository. The importer reads three KML layouts, UTF-8 and Latin-1 files, repairs invalid geometries, and publishes each semester whole or not at all. See [data sources](docs/data-sources.md) and [the data pipeline](docs/data-pipeline.md).

## Documentation

| File | Topic |
|------|-------|
| [docs/overview.md](docs/overview.md) | Product introduction, local setup, repository layout |
| [docs/architecture.md](docs/architecture.md) | Topology, schema, sign-in, assistant, request flow |
| [docs/api.md](docs/api.md) | Endpoints, refusals, limits |
| [docs/valuation-methodology.md](docs/valuation-methodology.md) | How valuations are calculated, limitations, caveats |
| [docs/data-sources.md](docs/data-sources.md) | OMI data formats and acquisition |
| [docs/data-pipeline.md](docs/data-pipeline.md) | Imports and semester handling |
| [docs/deployment.md](docs/deployment.md) | The server deployment, configuration, backups, rehearsal, tests |
| [docs/legal.md](docs/legal.md) | Data licensing, declared transaction values, personal data |

## License

The source code is MIT licensed -- see [LICENSE](LICENSE).

The licence covers the code only, not the data it processes. OMI data must be attributed as "Agenzia delle Entrate – OMI". See [docs/legal.md](docs/legal.md) before publishing any instance of this tool.
