# RouteCraft API and workers

FastAPI, PostgreSQL/PostGIS, a durable PostgreSQL job queue and the existing C++17 routing engine.

## Local startup

    docker compose -f web/backend/docker-compose.yml up --build
    docker compose -f web/backend/docker-compose.yml exec api alembic upgrade head

The API and worker are separate Compose services. The image exposes independent entrypoints: api, worker, and combined (for a single-host demo only).

## Queue contract

The API inserts each optimization or ingestion row and its `queue_jobs` row in the same transaction. The worker claims only optimize jobs using FOR UPDATE SKIP LOCKED. It applies a lease longer than the configured solver timeout, recovers expired leases, and retries at most twice by default. Empty-queue polling backs off from one to ten seconds.

The worker claims both optimize and ingest jobs with `FOR UPDATE SKIP LOCKED`. Graph ingestion downloads approved Geofabrik PBF extracts, clips them to the requested bounding box, builds a directed road graph, writes a checksummed artifact, and registers its coverage and metadata in `road_graph_versions`. Anonymous graph jobs use one-time access capabilities; only the capability hash is stored. Expired ingestion and optimization leases are recovered independently.

## Solver isolation

The worker materializes and checksum-verifies the graph, then launches app.solver_process as a child process. The native C++ library is loaded inside that child, so the operating system reclaims its address space on exit.

## 512 MiB benchmark

    GRAPH_FILE=/path/to/trichy.npz PAYLOAD_FILE=/path/to/optimization.json bash web/backend/scripts/benchmark-512m.sh

This constrains and measures the solver container. Also measure combined API, worker and child-process RSS on the actual host. Do not select Render Free if the combined peak leaves less than 75–100 MiB of headroom.

Use Neon PostgreSQL/PostGIS with a small connection pool. Run Alembic migrations before serving traffic. Keep optimization concurrency at one until the real Trichy graph has passed the memory benchmark.

## Public-first optimization access

The web workspace does not require registration or login. Public optimization
requests are rate-limited per client IP (30 region resolutions, 20 graph lookups,
and 5 optimization submissions per minute in the API process).

Anonymous optimization creation returns a one-time access capability. The API
stores only its SHA-256 hash and requires the original capability in the
`X-Job-Access-Token` header to read the job result or export its CSV. Keep the
capability in browser session storage; do not share it. Existing JWT registration,
login, and authenticated ownership remain available for future account features.

The current rate limiter is process-local. Production deployments with multiple
API replicas must also enforce equivalent limits at the ingress/API gateway.


## Production artifact storage

The API and worker must share durable graph-artifact storage. A single combined service can use a persistent `/data` disk; separate API and worker services must use the same S3-compatible bucket. The local filesystem fallback is suitable only when both processes share the same persistent filesystem. Do not deploy with ephemeral storage for real graph ingestion: service restarts would make registered graph artifacts unavailable.
