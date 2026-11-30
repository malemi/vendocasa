# VendoCasa Documentation

Italian Real Estate Valuation Tool powered by OMI data, PostGIS spatial queries, and an AI conversational agent.

## Documentation Overview

### Core

- **[Architecture](architecture.md)** - System architecture, tech stack, database schema, request flow
- **[Valuation Methodology](valuation-methodology.md)** - Geocoding, zone lookup, OMI quotations, correction coefficients, pricing guidance
- **[API Reference](api.md)** - REST endpoints, request/response examples, SSE streaming chat

### Data

- **[Data Sources](data-sources.md)** - OMI data ecosystem: CSV column schemas, KML structure, LinkZona join key, download procedures
- **[Data Pipeline](data-pipeline.md)** - Import scripts: zip scanning, CSV parsing, KML-to-PostGIS ingestion, semester detection

### Operations

- **[Deployment](deployment.md)** - The server deployment, configuration, backups, rehearsal, local development
- **[Legal](legal.md)** - OMI data licensing, declared transaction values, personal data kept

## Quick Navigation

### For Users

1. Open the landing page and click **"Valuta ora"**
2. A chat overlay opens (centered modal on desktop, fullscreen on mobile)
3. Sign in with your email: VendoCasa sends a link, with no password (free; each account may use up to $1 of the AI assistant per month)
4. Type an address (e.g. "Via Sottocorno 17, Milano, 62mq")
5. The AI agent asks about your property details conversationally
6. View the valuation inline with correction coefficients
7. Learn about agent incentive misalignment (Freakonomics)

### For Developers

1. Review **[Architecture](architecture.md)** for system design and database schema
2. Check **[API Reference](api.md)** for all endpoints including SSE streaming
3. Follow **[Deployment](deployment.md)** for local dev setup and production deployment
4. Read **[Data Pipeline](data-pipeline.md)** before running imports

### For Data Analysts

1. Start with **[Data Sources](data-sources.md)** to understand OMI CSV/KML formats
2. Review **[Valuation Methodology](valuation-methodology.md)** for the calculation pipeline
3. Check **[Legal](legal.md)** for data licensing constraints

## Architecture

```
visitor --> host Caddy --> web gateway (built frontend) --> FastAPI backend --> PostgreSQL + PostGIS
                                                              |                   |
                                                              +-- Sign-in links   +-- omi.zones (polygons)
                                                              |   and sessions    +-- omi.quotations (EUR/m2)
                                                              +-- AI Chat Agent   +-- omi.transactions
                                                              |   (Claude, SSE)   +-- omi.semester_import
                                                              +-- Spending caps   +-- app.* (accounts, ledger)
                                                              +-- Geocoding
                                                              +-- Spatial queries (ST_Intersects)
```

Everything runs on one server; see [Deployment](deployment.md).

### Key Components

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Frontend | React, Vite, Tailwind CSS v4, TypeScript | Dark landing page + centered chat overlay |
| Backend | FastAPI, Python 3.12+ | REST API, sign-in, geocoding, spatial queries, AI agent |
| Database | PostgreSQL + PostGIS | Zone polygons, quotation prices, transactions, accounts, spending ledger |
| Accounts | Emailed sign-in links, sessions in PostgreSQL | Registration and sign-in; the backend looks every request's session up |
| AI Agent | Anthropic Claude Sonnet 5.5, SSE streaming | Conversational property valuation, within monthly spending caps |
| Geocoding | Photon (primary), then Nominatim, then optional Google | Address to lat/lng conversion |

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 22.12+
- PostgreSQL with PostGIS (or `docker compose up -d`)
- OMI zip files from Agenzia delle Entrate (SPID required for download)

### Local Development

```bash
# 1. Database (PostGIS) and mail catcher, via Docker
docker compose up -d

# 2. Backend
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-dev.lock
cp .env.example .env
# Set DATABASE_URL and ANTHROPIC_API_KEY in .env; the rest fits the Docker services
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload

# 3. Frontend (new terminal)
cd frontend
npm ci
npm run dev

# 4. Import OMI data
cd backend
.venv/bin/python -m scripts.import_omi /path/to/omi/zips
```

The app runs at http://localhost:5173 with API proxy to http://localhost:8000.

### Environment Variables

This table covers basic setup. See [Deployment](deployment.md) for chat limits and all agent configuration defaults.

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | yes | PostgreSQL+PostGIS connection string |
| `ANTHROPIC_API_KEY` | yes | Required at backend startup for the chat agent |
| `PUBLIC_URL`, `SMTP_*` | for sign-in | The site's origin and the mail account that sends the links |
| `OWNER_EMAIL` | for owner routes | The owner's address |
| `GOOGLE_GEOCODING_API_KEY` | no | Google Maps fallback geocoder |
| `CORS_ORIGINS` | production | Comma-separated allowed origins |
| `DATA_DIR` | for import | Path to OMI zip files |

## Data Source

The source-data counts below are reference estimates, not verified inventory for the current database or local files.

The base quotation data comes from the **Osservatorio del Mercato Immobiliare (OMI)**, part of the Agenzia delle Entrate. OMI publishes semiannual expert-assessed EUR/m2 price ranges for ~27,000 zones covering all of Italy.

Each semester provides:
- **~158,000 quotation rows** (price ranges by zone, property type, conservation state)
- **~27,000 KML polygons** in ~7,900 files, one per municipality (zone boundaries for PostGIS spatial queries)
- **~27,000 zone descriptions** (municipality, fascia, zone code)

See **[Data Sources](data-sources.md)** for full CSV/KML column schemas and **[Data Pipeline](data-pipeline.md)** for the import process.

## How Valuation Works

```
Address --> Geocode --> Zone Lookup --> OMI Quotations --> Basic Estimate
                                                               |
                                                               v
                                                     AI Agent asks about:
                                                     conservation, floor,
                                                     exposure, noise, etc.
                                                               |
                                                               v
                                                     Correction Coefficients
                                                     applied (+/- %)
                                                               |
                                                               v
                                                     Enhanced Estimate
```

1. **Geocoding**: Address to lat/lng (Photon, then Nominatim, then optional Google; no DB cache)
2. **Zone lookup**: `ST_Intersects` finds which OMI polygon contains the point
3. **Quotation retrieval**: EUR/m2 min/max for zone + property type + conservation state
4. **Basic estimate**: Midpoint of price range * surface area
5. **Enhanced estimate**: AI agent collects property details conversationally, applies correction coefficients (Italian appraisal methodology)
6. **Agent incentives**: Freakonomics-based education on real estate agent behavior

See **[Valuation Methodology](valuation-methodology.md)** for the complete calculation pipeline and coefficient table.

## Repository Structure

- `backend/`: the FastAPI application, the OMI import scripts, the Alembic migrations and the tests.
- `frontend/`: the React application, its API client and the browser journeys.
- `deploy/`: the server deployment. `Dockerfile` is the backend image, and `docker-compose.yml` the development services.
- `docs/`: this documentation.

The file-by-file tree is in [Architecture](architecture.md).

## Deployment

Production is one Docker Compose project on one server, behind the host's Caddy. Local development uses the Vite server, `uvicorn --reload`, and Docker for the database and a mail catcher. See **[Deployment](deployment.md)**.

## Legal

The following is the project's recorded data-use guidance; current licensing and legal interpretations require independent verification.

The OMI databases are available under CC BY 4.0, with attribution. Registered users receive the declared transaction values, which the owner enters by hand. See **[Legal](legal.md)** for the sources and their terms.

---

**Data source:** Agenzia delle Entrate -- Osservatorio del Mercato Immobiliare (OMI)
