# RouteCraft API and workers

This service layer connects the web client, PostgreSQL/PostGIS graph registry,
Redis job queue, automatic OSM ingestion package and the preserved C++17
optimizer.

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
For multi-instance production deployments, configure S3-compatible object
storage. The ingestion worker uploads immutable graph artifacts and the
optimization worker materializes one artifact into a temporary local file
before loading the native engine.

## Neon PostgreSQL

The schema uses PostgreSQL features and the PostGIS extension. Neon is the
recommended managed database for production; the existing Alembic migration
enables PostGIS with CREATE EXTENSION IF NOT EXISTS postgis.

1. Create a dedicated Neon project for RouteCraft and choose a region close to
   the API and workers (for users in India, Singapore is a reasonable starting
   point; benchmark against the actual deployment region).
2. Enable PostGIS if it is not already available, then run the migration once
   from the release job: alembic upgrade head.
3. Set DATABASE_URL to the Neon pooled connection string. Use the hostname
   containing -pooler, SQLAlchemy's postgresql+asyncpg driver, and append
   ssl=require&prepared_statement_cache_size=0 to the URL query string.
4. Keep DATABASE_POOL_SIZE small (3 for the API, 1 for each worker), set
   DATABASE_MAX_OVERFLOW=0 and DATABASE_STATEMENT_CACHE_SIZE=0 for pooled
   connections so service replicas do not exhaust the database connection budget.
5. Do not expose the database URL in frontend variables or commit it to Git.

Example URL shape (replace placeholders with the values Neon provides):

    postgresql+asyncpg://ROLE:PASSWORD@EP-ENDPOINT-pooler.REGION.aws.neon.tech/neondb?ssl=require&prepared_statement_cache_size=0

Use the direct (non-pooler) connection string only for migrations or
administrative operations if the migration runner requires session-level
behavior. Do not point the frontend directly at Neon; all database access goes
through FastAPI.

## Memory and worker sizing

The API, ingestion worker and optimization worker should be separate services
built from the same image. Start with these deployment limits and measure real
regional extracts before increasing them:

| Service | Concurrency | Initial memory limit | Notes |
| --- | ---: | ---: | --- |
| API | normal HTTP concurrency | 512 MiB | small DB pool; no graph loading |
| Ingestion worker | 1 job | 4 GiB | PBF clipping and Python graph construction are memory-heavy |
| Optimization worker | 1 job | 2 GiB | loads one compact graph artifact per job |
| Redis | shared queue | 256 MiB | use a managed Redis service or separate instance |

These are starting limits, not guaranteed minimums. Large Geofabrik extracts
may require more RAM, so benchmark peak RSS for the target regions. Do not
increase ingestion concurrency to improve throughput until peak memory per job
has been measured. Keep graph artifacts in S3-compatible object storage rather
than a shared ephemeral filesystem when services run on different hosts.

## Authentication

The API includes email/password registration and login. Passwords are stored
using Argon2id hashes; API access uses short-lived signed bearer tokens.
Ingestion and optimization job records are scoped to the authenticated user.
The frontend keeps the access token in session storage.

## Production checklist

- Set a strong JWT_SECRET_KEY and explicit CORS_ORIGINS.
- Use Neon pooled DATABASE_URL, managed Redis and S3-compatible graph storage.
- Run Alembic migrations as a one-off release step before serving traffic.
- Keep ingestion and optimization worker replicas separate and memory-bounded.
- Add authentication rate limits, email verification and password recovery.
- Configure a production map-tile provider with suitable usage rights.
- Add turn restrictions, conditional access and vehicle profiles before
  promising commercial-vehicle compliance.
- Graph times and costs are estimates, not live traffic or actual fuel pricing.
