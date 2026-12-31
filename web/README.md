# RouteCraft Web Edition

A Next.js and Leaflet planning interface for the existing C++17 multi-depot vehicle-routing engine. FastAPI uses PostgreSQL/PostGIS for application data and a durable job queue. The native solver runs in a child process.

## Components

- frontend/: Next.js, TypeScript and Leaflet
- backend/: FastAPI, PostgreSQL/PostGIS, JWT and PostgreSQL queue worker
- ingestion/: Geofabrik PBF ingestion pipeline (not claimed by the demo worker)
- native/: C ABI and Python adapter for the existing C++17 engine

## Local startup

    docker compose -f web/backend/docker-compose.yml up --build
    docker compose -f web/backend/docker-compose.yml exec api alembic upgrade head

Then run the frontend from web/frontend with npm install and npm run dev.

## Deployment architecture

Use Neon PostgreSQL/PostGIS for application data and job coordination. Jobs are claimed with FOR UPDATE SKIP LOCKED, leases and bounded retries; Redis and ARQ are removed. API and worker have separate entrypoints. The demo worker claims optimize jobs only; ingest remains reserved in the queue schema.

The fixed-region demo uses a prebuilt Trichy graph. Install and register that artifact before enabling optimization. See web/backend/README.md for queue semantics and the 512 MiB benchmark.
