from __future__ import annotations

import asyncio
import hashlib
import shutil
import tempfile
import uuid
from pathlib import Path

from arq.connections import RedisSettings
from geoalchemy2.shape import from_shape
from shapely.geometry import box
from sqlalchemy import select

from app.core.config import get_settings
from app.db import SessionLocal, engine
from app.models import IngestionJob, OptimizationJob, RoadGraph
from app.storage import ArtifactStorage
from routecraft_ingestion.pipeline import ingest_selection, save_graph_artifact
from routecraft_ingestion.regions import BoundingBox, RegionExtract, RegionSelection
from routecraft_native import NativeEngine
from routecraft_ingestion.graph_builder import project_lon_lat

settings = get_settings()


def _restore_selection(payload: dict) -> RegionSelection:
    return RegionSelection(
        requested_bbox=BoundingBox(**payload["requested_bbox"]),
        extracts=tuple(RegionExtract(**item) for item in payload["extracts"]),
    )


async def ingest_region_job(ctx: dict, job_id: str, payload: dict) -> None:
    job_uuid = uuid.UUID(job_id)
    async with SessionLocal() as session:
        job = await session.get(IngestionJob, job_uuid)
        if not job:
            return
        job.status = "processing"
        job.progress = 5
        await session.commit()

    work_dir: Path | None = None
    artifact_path: Path | None = None
    artifact_uri: str | None = None
    metadata_path: Path | None = None
    storage = ArtifactStorage(settings)
    try:
        selection = _restore_selection(payload)
        work_dir = settings.graph_storage_dir / "work" / job_id
        graph, metadata = await asyncio.to_thread(
            ingest_selection,
            selection,
            work_dir,
            max_download_bytes=settings.max_ingestion_download_bytes,
            command_timeout_seconds=settings.ingestion_timeout_seconds,
        )
        artifact_path = settings.graph_storage_dir / "artifacts" / f"{job_id}.npz"
        artifact = await asyncio.to_thread(save_graph_artifact, graph, metadata, artifact_path)
        metadata_path = Path(artifact["metadata_path"])
        artifact_uri = await asyncio.to_thread(
            storage.persist, artifact_path, "graphs/" + job_id + ".npz"
        )
        if artifact_uri.startswith("s3://"):
            artifact_path.unlink(missing_ok=True)
            metadata_path.unlink(missing_ok=True)
        await asyncio.to_thread(shutil.rmtree, work_dir, True)
        coverage = from_shape(
            box(
                selection.requested_bbox.min_lon,
                selection.requested_bbox.min_lat,
                selection.requested_bbox.max_lon,
                selection.requested_bbox.max_lat,
            ), srid=4326,
        )
        async with SessionLocal() as session:
            job = await session.get(IngestionJob, job_uuid)
            if not job:
                return
            road_graph = RoadGraph(
                status="ready",
                source_provider="Geofabrik",
                region_ids=sorted(item.region_id for item in selection.extracts),
                coverage=coverage,
                artifact_path=artifact_uri,
                artifact_sha256=artifact["sha256"],
                graph_schema_version=1,
                node_count=artifact["node_count"],
                directed_edge_count=artifact["directed_edge_count"],
                metadata_json=metadata,
            )
            session.add(road_graph)
            await session.flush()
            job.status = "completed"
            job.progress = 100
            job.graph_id = road_graph.id
            await session.commit()
    except Exception as exc:
        if work_dir is not None:
            await asyncio.to_thread(shutil.rmtree, work_dir, True)
        if artifact_uri is not None:
            await asyncio.to_thread(storage.delete, artifact_uri)
        elif artifact_path is not None:
            artifact_path.unlink(missing_ok=True)
        if metadata_path is not None:
            metadata_path.unlink(missing_ok=True)
        async with SessionLocal() as session:
            job = await session.get(IngestionJob, job_uuid)
            if job:
                job.status = "failed"
                job.progress = 100
                job.error_message = str(exc)[:2000]
                await session.commit()
        raise


async def optimize_route_job(ctx: dict, job_id: str, graph_id: str, payload: dict) -> None:
    job_uuid = uuid.UUID(job_id)
    graph_uuid = uuid.UUID(graph_id)
    async with SessionLocal() as session:
        job = await session.get(OptimizationJob, job_uuid)
        graph = await session.get(RoadGraph, graph_uuid)
        if not job or not graph or graph.status != "ready":
            return
        job.status = "processing"
        job.progress = 10
        artifact_path = graph.artifact_path
        artifact_sha256 = graph.artifact_sha256
        graph_schema_version = graph.graph_schema_version
        await session.commit()

    try:
        def run_native() -> list[dict]:
            if graph_schema_version != 1:
                raise ValueError("The selected road graph schema version is not supported.")
            with tempfile.TemporaryDirectory(prefix="routecraft-graph-") as temp_dir:
                local_graph = ArtifactStorage(settings).materialize(
                    artifact_path, Path(temp_dir) / "graph.npz"
                )
                digest = hashlib.sha256()
                with local_graph.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                if digest.hexdigest() != artifact_sha256:
                    raise ValueError("Road graph artifact checksum verification failed.")
                with NativeEngine() as native:
                    native.load_graph_artifact(str(local_graph))
                    weights = payload["weights"]
                    weight_total = (
                        weights["distance"] + weights["time"] + weights["cost"]
                    )
                    native.set_weights(
                        weights["distance"] / weight_total,
                        weights["time"] / weight_total,
                        weights["cost"] / weight_total,
                    )
                    customers = []
                    for item in payload["customers"]:
                        x, y = project_lon_lat(item["longitude"], item["latitude"])
                        customers.append({
                            "id": item["id"], "name": item["name"],
                            "x": x, "y": y, "demand": item["demand"],
                        })
                    depots = []
                    for item in payload["depots"]:
                        x, y = project_lon_lat(item["longitude"], item["latitude"])
                        depots.append({
                            "id": item["id"], "name": item["name"],
                            "x": x, "y": y,
                            "dedicated_vehicles": item["dedicated_vehicles"],
                            "max_adhoc_vehicles": item["max_adhoc_vehicles"],
                        })
                    from app.services.multi_depot_planner import MultiDepotPlanner
                    planner = MultiDepotPlanner(native)
                    return planner.optimize(
                        customers,
                        depots,
                        capacity=payload["fleet"]["vehicle_capacity"],
                        use_savings=payload["algorithm"] == "savings",
                    )

        routes = await asyncio.to_thread(run_native)
        coordinates_by_id = {
            item["id"]: [item["latitude"], item["longitude"]]
            for item in payload["customers"] + payload["depots"]
        }
        for route in routes:
            if not route["geometry"]:
                depot_coordinate = coordinates_by_id[route["depot_id"]]
                route["geometry"] = (
                    [depot_coordinate]
                    + [coordinates_by_id[customer_id] for customer_id in route["stop_ids"]]
                    + [depot_coordinate]
                )
                route["geometry_segments_fallback"] = [
                    True for _ in range(len(route["geometry"]) - 1)
                ]
        result = {
            "routes": routes,
            "route_count": len(routes),
            "served_customers": sum(len(route["stop_ids"]) for route in routes),
            "total_distance_km": sum(route["distance_km"] for route in routes),
            "total_estimated_minutes": sum(route["travel_minutes"] for route in routes),
            "total_estimated_cost": sum(route["estimated_cost"] for route in routes),
            "has_virtual_routes": any(route["fleet_tier"] == 2 for route in routes),
            "metrics_are_estimates": True,
        }
        async with SessionLocal() as session:
            job = await session.get(OptimizationJob, job_uuid)
            if job:
                job.status = "completed"
                job.progress = 100
                job.result_json = result
                await session.commit()
    except Exception as exc:
        async with SessionLocal() as session:
            job = await session.get(OptimizationJob, job_uuid)
            if job:
                job.status = "failed"
                job.progress = 100
                job.error_message = str(exc)[:2000]
                await session.commit()
        raise


async def shutdown_worker(ctx: dict) -> None:
    await engine.dispose()


class IngestionWorkerSettings:
    functions = [ingest_region_job]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    queue_name = settings.ingestion_queue_name
    max_jobs = settings.ingestion_worker_max_jobs
    job_timeout = settings.ingestion_timeout_seconds + 300
    keep_result = 3600
    on_shutdown = shutdown_worker


class OptimizationWorkerSettings:
    functions = [optimize_route_job]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    queue_name = settings.optimization_queue_name
    max_jobs = settings.optimization_worker_max_jobs
    job_timeout = settings.optimization_timeout_seconds
    keep_result = 3600
    on_shutdown = shutdown_worker
