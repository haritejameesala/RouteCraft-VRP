from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import socket
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import text
from app.core.config import get_settings
from app.db import SessionLocal, engine
from app.models import IngestionJob, OptimizationJob, QueueJob, RoadGraph
from routecraft_ingestion.pipeline import ingest_selection, save_graph_artifact
from routecraft_ingestion.regions import BoundingBox, RegionExtract, RegionSelection
from geoalchemy2.shape import from_shape
from shapely.geometry import box
from app.storage import ArtifactStorage

settings = get_settings()
logger = logging.getLogger("routecraft.worker")
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"

RECOVER_SQL = text("""
WITH expired AS (
  UPDATE queue_jobs
  SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
      available_at = now(), locked_by = NULL, lease_expires_at = NULL,
      last_error = COALESCE(last_error, 'Worker lease expired before completion.'),
      updated_at = now()
  WHERE job_type = 'optimize' AND status = 'processing' AND lease_expires_at < now()
  RETURNING job_id, status, last_error
)
UPDATE optimization_jobs AS j
SET status = CASE WHEN expired.status = 'failed' THEN 'failed' ELSE 'queued' END,
    progress = CASE WHEN expired.status = 'failed' THEN 100 ELSE 0 END,
    error_message = CASE WHEN expired.status = 'failed' THEN expired.last_error ELSE NULL END,
    updated_at = now()
FROM expired WHERE j.id = expired.job_id
""")

RECOVER_INGEST_SQL = text("""
WITH expired AS (
  UPDATE queue_jobs
  SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
      available_at = now(), locked_by = NULL, lease_expires_at = NULL,
      last_error = COALESCE(last_error, 'Worker lease expired before completion.'), updated_at = now()
  WHERE job_type = 'ingest' AND status = 'processing' AND lease_expires_at < now()
  RETURNING job_id, status, last_error
)
UPDATE ingestion_jobs AS j
SET status = CASE WHEN expired.status = 'failed' THEN 'failed' ELSE 'queued' END,
    progress = CASE WHEN expired.status = 'failed' THEN 100 ELSE 0 END,
    error_message = CASE WHEN expired.status = 'failed' THEN expired.last_error ELSE NULL END,
    updated_at = now()
FROM expired WHERE j.id = expired.job_id
""")

CLAIM_SQL = text("""
WITH candidate AS (
  SELECT id FROM queue_jobs
  WHERE job_type IN ('optimize', 'ingest') AND status = 'queued' AND available_at <= now()
  ORDER BY created_at, id
  LIMIT 1 FOR UPDATE SKIP LOCKED
)
UPDATE queue_jobs q
SET status='processing', attempts=q.attempts+1, locked_by=:worker_id,
    lease_expires_at=now() + (:lease_seconds * interval '1 second'), updated_at=now()
FROM candidate WHERE q.id=candidate.id
RETURNING q.id, q.job_id, q.job_type, q.attempts, q.max_attempts
""")

async def claim_job():
    async with SessionLocal() as session:
        await session.execute(RECOVER_SQL)
        await session.execute(RECOVER_INGEST_SQL)
        row = (await session.execute(CLAIM_SQL, {
            "worker_id": WORKER_ID,
            "lease_seconds": max(settings.job_lease_seconds, settings.optimization_timeout_seconds + 120, settings.ingestion_timeout_seconds + 600),
        })).mappings().first()
        await session.commit()
        return dict(row) if row else None

async def execute_job(item: dict):
    job_id = uuid.UUID(str(item["job_id"]))
    async with SessionLocal() as session:
        job = await session.get(OptimizationJob, job_id)
        if not job:
            await session.execute(text("UPDATE queue_jobs SET status='failed', last_error='Missing optimization row', locked_by=NULL, lease_expires_at=NULL WHERE id=:id"), {"id": item["id"]})
            await session.commit()
            return
        graph = await session.get(RoadGraph, job.graph_id)
        if not graph or graph.status != "ready":
            job.status, job.progress, job.error_message = "failed", 100, "Selected road graph is unavailable."
            await session.execute(text("UPDATE queue_jobs SET status='failed', last_error=:e, locked_by=NULL, lease_expires_at=NULL WHERE id=:id"), {"id": item["id"], "e": job.error_message})
            await session.commit()
            return
        job.status, job.progress = "processing", 10
        graph_path, checksum, schema_version = graph.artifact_path, graph.artifact_sha256, graph.graph_schema_version
        payload = job.request_payload
        await session.commit()

    try:
        if schema_version != 1:
            raise ValueError("Unsupported road graph schema version.")
        with tempfile.TemporaryDirectory(prefix="routecraft-solver-") as directory:
            graph_file = Path(directory) / "graph.npz"
            payload_file = Path(directory) / "payload.json"
            result_file = Path(directory) / "result.json"
            local_graph = await asyncio.to_thread(ArtifactStorage(settings).materialize, graph_path, graph_file)
            digest_state = hashlib.sha256()
            with local_graph.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest_state.update(chunk)
            digest = digest_state.hexdigest()
            if digest != checksum:
                raise ValueError("Road graph artifact checksum verification failed.")
            payload_file.write_text(json.dumps(payload), encoding="utf-8")
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "app.solver_process",
                "--graph", str(local_graph), "--payload", str(payload_file), "--output", str(result_file),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, stderr = await asyncio.wait_for(process.communicate(), timeout=settings.optimization_timeout_seconds)
            except asyncio.TimeoutError:
                process.kill()
                await process.communicate()
                raise TimeoutError("Native solver exceeded its configured timeout.")
            if process.returncode != 0:
                raise RuntimeError(stderr.decode("utf-8", errors="replace")[-4000:])
            if not result_file.exists():
                raise RuntimeError("Solver exited without producing a result.")
            result = json.loads(result_file.read_text(encoding="utf-8"))

        async with SessionLocal() as session:
            ownership = await session.execute(text(
                "UPDATE queue_jobs SET status='completed', locked_by=NULL, lease_expires_at=NULL, "
                "last_error=NULL, updated_at=now() WHERE id=:id AND locked_by=:worker RETURNING id"
            ), {"id": item["id"], "worker": WORKER_ID})
            if ownership.scalar_one_or_none() is not None:
                job = await session.get(OptimizationJob, job_id)
                if job:
                    job.status, job.progress, job.result_json, job.error_message = "completed", 100, result, None
            await session.commit()
    except Exception as exc:
        error = str(exc)[:2000]
        retry = int(item["attempts"]) < int(item["max_attempts"])
        async with SessionLocal() as session:
            ownership = await session.execute(text("""
              UPDATE queue_jobs SET status=:status, available_at=now() + (:delay * interval '1 second'),
                locked_by=NULL, lease_expires_at=NULL, last_error=:error, updated_at=now()
              WHERE id=:id AND locked_by=:worker RETURNING id
            """), {"status": "queued" if retry else "failed", "delay": min(30, 2 ** int(item["attempts"])), "error": error, "id": item["id"], "worker": WORKER_ID})
            if ownership.scalar_one_or_none() is not None:
                job = await session.get(OptimizationJob, job_id)
                if job:
                    job.status = "queued" if retry else "failed"
                    job.progress = 0 if retry else 100
                    job.error_message = None if retry else error
            await session.commit()
        logger.exception("Optimization job %s failed; retry=%s", job_id, retry)

async def execute_ingestion(item: dict):
    job_id = uuid.UUID(str(item['job_id']))
    async with SessionLocal() as session:
        job = await session.get(IngestionJob, job_id)
        if not job:
            await session.execute(text("UPDATE queue_jobs SET status='failed', last_error='Missing ingestion row', locked_by=NULL, lease_expires_at=NULL WHERE id=:id"), {'id': item['id']})
            await session.commit()
            return
        job.status, job.progress = 'processing', 5
        payload = job.request_payload
        await session.commit()
    try:
        bbox = BoundingBox(**payload['requested_bbox'])
        extracts = tuple(RegionExtract(region_id=str(row['region_id']), name=str(row['name']), pbf_url=str(row['pbf_url']), bounds=tuple(row['bounds'])) for row in payload['extracts'])
        selection = RegionSelection(bbox, extracts)
        root = settings.graph_storage_dir / 'ingestion' / str(job_id)
        graph, metadata = await asyncio.to_thread(ingest_selection, selection, root / 'work', max_download_bytes=settings.max_ingestion_download_bytes, command_timeout_seconds=settings.ingestion_timeout_seconds)
        artifact = await asyncio.to_thread(save_graph_artifact, graph, metadata, root / 'road-graph.npz')
        stored_path = await asyncio.to_thread(ArtifactStorage(settings).persist, artifact['artifact_path'], 'road-graphs/' + artifact['sha256'] + '.npz')
        coverage = from_shape(box(*metadata['actual_graph_bounds']), srid=4326)
        async with SessionLocal() as session:
            ownership = await session.execute(text("UPDATE queue_jobs SET status='completed', locked_by=NULL, lease_expires_at=NULL, last_error=NULL, updated_at=now() WHERE id=:id AND locked_by=:worker RETURNING id"), {'id': item['id'], 'worker': WORKER_ID})
            if ownership.scalar_one_or_none() is not None:
                graph_row = RoadGraph(status='ready', source_provider='Geofabrik', region_ids=sorted(extract.region_id for extract in extracts), coverage=coverage, artifact_path=stored_path, artifact_sha256=artifact['sha256'], graph_schema_version=1, node_count=artifact['node_count'], directed_edge_count=artifact['directed_edge_count'], metadata_json=metadata)
                session.add(graph_row)
                await session.flush()
                job = await session.get(IngestionJob, job_id)
                if job:
                    job.status, job.progress, job.graph_id, job.error_message = 'completed', 100, graph_row.id, None
            await session.commit()
    except Exception as exc:
        error = str(exc)[:2000]
        retry = int(item['attempts']) < int(item['max_attempts'])
        async with SessionLocal() as session:
            ownership = await session.execute(text("UPDATE queue_jobs SET status=:status, available_at=now() + (:delay * interval '1 second'), locked_by=NULL, lease_expires_at=NULL, last_error=:error, updated_at=now() WHERE id=:id AND locked_by=:worker RETURNING id"), {'status': 'queued' if retry else 'failed', 'delay': min(60, 2 ** int(item['attempts'])), 'error': error, 'id': item['id'], 'worker': WORKER_ID})
            if ownership.scalar_one_or_none() is not None:
                job = await session.get(IngestionJob, job_id)
                if job:
                    job.status, job.progress = ('queued' if retry else 'failed'), (0 if retry else 100)
                    job.error_message = None if retry else error
            await session.commit()
        logger.exception('Graph ingestion job %s failed; retry=%s', job_id, retry)

async def run_worker():
    delay = settings.job_poll_min_seconds
    logger.info("Worker %s started; claiming ingestion and optimization jobs", WORKER_ID)
    try:
        while True:
            try:
                item = await claim_job()
                if item:
                    delay = settings.job_poll_min_seconds
                    await (execute_ingestion(item) if item['job_type'] == 'ingest' else execute_job(item))
                else:
                    await asyncio.sleep(delay)
                    delay = min(settings.job_poll_max_seconds, max(settings.job_poll_min_seconds, delay * 1.7))
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Queue polling failed")
                await asyncio.sleep(min(settings.job_poll_max_seconds, max(delay, 2)))
    finally:
        await engine.dispose()

if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(run_worker())
