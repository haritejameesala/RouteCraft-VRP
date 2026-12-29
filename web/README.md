# RouteCraft Web Edition

RouteCraft Web is the web application layer for the existing C++17 multi-depot
vehicle-routing engine. The native algorithms remain in the original
Source/DSA files; the web API calls them through a small C ABI and Python
ctypes adapter.

## Components

- frontend/: Next.js, TypeScript and Leaflet planning workspace
- backend/: FastAPI, PostgreSQL/PostGIS, JWT authentication and ARQ workers
- ingestion/: automatic Geofabrik PBF region resolution and OSM road-graph build
- native/: C ABI and Python bindings for the existing C++17 engine

## Local startup

    docker compose -f web/backend/docker-compose.yml up --build
    docker compose -f web/backend/docker-compose.yml exec api alembic upgrade head

Then start the frontend:

    cd web/frontend
    cp .env.example .env.local
    npm install
    npm run dev

Open http://localhost:3000, create an account, place a depot and customers,
configure the fleet and optimize.

## Production topology

Use Neon PostgreSQL with PostGIS for relational data and graph metadata, a
managed Redis instance for ARQ queues, and S3-compatible object storage for
immutable graph artifacts. Run FastAPI, the PBF ingestion worker and the C++
optimization worker as independent services. Keep database pools small and
worker concurrency at one until memory profiling supports higher throughput.

See backend/README.md for the Neon connection-string format, migration steps,
worker memory starting points and production checklist.

## Automatic road data

The frontend sends depot/customer coordinates. The backend resolves suitable
Geofabrik regional PBF extracts, queues download and clipping, builds a directed
weighted road graph and stores a versioned artifact. A ready graph is reused
for subsequent requests whose area is covered by that artifact and whose age
is within the configured graph-refresh window.

Map tiles are a separate visual layer. The routing engine uses the imported
graph and C++ Dijkstra paths. Disconnected legs are explicitly marked and shown
as dashed fallback links.
