# RouteCraft API and workers

This service layer connects the web client, PostGIS graph registry, Redis job
queue, automatic OSM ingestion package and the preserved C++17 optimizer.

## Local startup

From the repository root:

    docker compose -f web/backend/docker-compose.yml up --build

In another terminal, run the initial schema migration:

    docker compose -f web/backend/docker-compose.yml exec api alembic upgrade head

API docs: http://localhost:8000/docs
Liveness: http://localhost:8000/health/live
Readiness: http://localhost:8000/api/v1/health/ready

## Main flow

1. POST /api/v1/regions/resolve with depot and customer coordinates.
2. POST /api/v1/graphs/ensure to reuse a suitable graph or enqueue ingestion.
3. Poll GET /api/v1/jobs/{job_id} until ingestion completes.
4. POST /api/v1/optimizations with the graph ID, locations, fleet and weights.
5. Poll GET /api/v1/optimizations/{job_id} for the route plan.

Both ingestion and optimization run in ARQ workers, not in the HTTP request
process. The API and worker share the graph-storage volume in local Compose.
For multi-instance production deployments, configure S3_BUCKET and the
S3-compatible endpoint/credentials. The worker uploads immutable graph artifacts
to object storage and optimization workers materialize them into a temporary
local file before loading the native engine. Local shared-volume storage remains
available for development.

## Authentication

The API includes email/password registration and login. Passwords are stored
using Argon2id hashes; API access uses short-lived signed bearer tokens.
Ingestion and optimization job records are scoped to the authenticated user.
The frontend keeps the access token in session storage, so a browser refresh
retains the current tab session but closing the tab clears it.

## Production notes

- Set DATABASE_URL, REDIS_URL, JWT_SECRET_KEY, CORS_ORIGINS and graph storage
  settings through deployment environment variables; never use the development
  JWT secret in production.
- Put authentication endpoints behind rate limiting and add email verification
  and password recovery before a public launch.
- Run Alembic migrations as a one-off release step before serving traffic.
- Run the API, ingestion worker and optimization worker as separate services
  from the same container image.
- Give ingestion workers bounded CPU, memory, download size and job concurrency.
- Add authentication and tenant ownership before exposing user-owned plans;
  the current API is a backend foundation and is not yet safe for public,
  multi-tenant production traffic.
- Graph times and costs remain estimates. No live traffic or actual fuel-price
  data is integrated.
