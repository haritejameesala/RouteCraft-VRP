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

1. Start PostGIS, Redis, the API, ingestion worker and optimization worker:

       docker compose -f web/backend/docker-compose.yml up --build

2. Apply database migrations:

       docker compose -f web/backend/docker-compose.yml exec api alembic upgrade head

3. Start the frontend in another terminal:

       cd web/frontend
       cp .env.example .env.local
       npm install
       npm run dev

4. Open http://localhost:3000, create an account, place a depot and customers,
   configure the fleet and optimize.

## Automatic road data

The frontend sends depot/customer coordinates. The backend resolves the
smallest suitable Geofabrik regional PBF extracts, queues download and clipping,
builds a directed weighted road graph and stores a versioned artifact. A ready
graph is reused for subsequent requests whose area is covered by that artifact
and whose age is within the configured graph-refresh window (seven days by
default).

Map tiles are a separate visual layer. The routing engine uses the imported
graph and C++ Dijkstra paths. Disconnected legs are explicitly marked and shown
as dashed fallback links.

## Production requirements before public launch

- Configure a strong JWT_SECRET_KEY and explicit CORS_ORIGINS.
- Configure S3-compatible object storage for graph artifacts when API and worker
  run on different hosts.
- Configure a production map-tile provider with suitable usage rights.
- Add authentication rate limits, email verification and password recovery.
- Add turn restrictions, conditional access and vehicle profiles to the OSM
  ingestion model before promising commercial-vehicle compliance.
- Profile regional PBF memory/CPU usage and tune worker resources.
- Run database migrations as a release step and monitor worker failures.
- The current ETA and cost model is estimated from OSM tags; it is not live
  traffic, actual fuel pricing or an exact VRP optimum.
