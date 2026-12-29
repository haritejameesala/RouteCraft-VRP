from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from fastapi.concurrency import run_in_threadpool
from geoalchemy2.shape import from_shape
from shapely.geometry import box
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.core.config import get_settings
from app.db import get_session
from app.models import IngestionJob, OptimizationJob, RoadGraph, User
from app.schemas import (
    EnsureGraphRequest, EnsureGraphResponse, JobResponse, OptimizationJobResponse,
    OptimizationRequest, RegionResolveRequest, RegionResolveResponse,
)
from routecraft_ingestion.regions import GeofabrikRegionResolver

router = APIRouter()
settings = get_settings()


def _coordinates(request: RegionResolveRequest) -> list[tuple[float, float]]:
    return [(item.longitude, item.latitude) for item in request.locations]


@lru_cache(maxsize=1)
def _region_resolver() -> GeofabrikRegionResolver:
    return GeofabrikRegionResolver(settings.geofabrik_index_url)


def _resolve(request: RegionResolveRequest):
    return _region_resolver().resolve_points(
        _coordinates(request), buffer_km=request.buffer_km
    )


def _selection_payload(selection) -> dict:
    return {
        "requested_bbox": asdict(selection.requested_bbox),
        "extracts": [asdict(item) for item in selection.extracts],
    }


def _request_hash(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _bbox_polygon(bbox: dict):
    return from_shape(
        box(bbox["min_lon"], bbox["min_lat"], bbox["max_lon"], bbox["max_lat"]),
        srid=4326,
    )


@router.get("/health/ready", tags=["health"])
async def readiness(request: Request, session: AsyncSession = Depends(get_session)):
    try:
        await session.execute(select(1))
        await request.app.state.redis.ping()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="A required dependency is unavailable.") from exc
    return {"status": "ready", "database": "connected", "redis": "connected"}


@router.post("/regions/resolve", response_model=RegionResolveResponse, tags=["regions"])
async def resolve_region(
    payload: RegionResolveRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        selection = await run_in_threadpool(_resolve, payload)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "requested_bbox": asdict(selection.requested_bbox),
        "extracts": [asdict(item) for item in selection.extracts],
    }


@router.post("/graphs/ensure", response_model=EnsureGraphResponse, tags=["graphs"])
async def ensure_graph(
    payload: EnsureGraphRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    try:
        selection = await run_in_threadpool(_resolve, payload)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    selection_data = _selection_payload(selection)
    request_hash = _request_hash(selection_data)
    bbox = selection_data["requested_bbox"]
    region_ids = sorted(item["region_id"] for item in selection_data["extracts"])

    # Serialize concurrent requests for the same region request before checking
    # for a reusable graph or creating a single ingestion job.
    lock_key = int.from_bytes(bytes.fromhex(request_hash[:16]), "big", signed=True)
    await session.execute(select(func.pg_advisory_xact_lock(lock_key)))

    existing_graph = await session.scalar(
        select(RoadGraph)
        .where(RoadGraph.status == "ready")
        .where(RoadGraph.region_ids == region_ids)
        .where(
            RoadGraph.created_at >= datetime.now(timezone.utc)
            - timedelta(days=settings.graph_refresh_days)
        )
        .where(func.ST_Covers(RoadGraph.coverage, func.ST_MakeEnvelope(
            bbox["min_lon"], bbox["min_lat"], bbox["max_lon"], bbox["max_lat"], 4326
        )))
        .order_by(RoadGraph.created_at.desc())
        .limit(1)
    )
    if existing_graph:
        return EnsureGraphResponse(status="ready", graph_id=existing_graph.id, reused=True)

    job = await session.scalar(
        select(IngestionJob).where(
            IngestionJob.request_hash == request_hash,
            IngestionJob.user_id == current_user.id,
        )
    )
    if job and job.status in {"queued", "processing"}:
        return EnsureGraphResponse(status=job.status, job_id=job.id)
    if job:
        job.status = "queued"
        job.progress = 0
        job.error_message = None
        job.request_payload = selection_data
    else:
        job = IngestionJob(
            user_id=current_user.id,
            request_hash=request_hash,
            request_payload=selection_data,
        )
        session.add(job)
    await session.commit()

    try:
        await request.app.state.redis.enqueue_job(
            "ingest_region_job", str(job.id), selection_data,
            _job_id=f"routecraft-ingest-{job.id}-{uuid.uuid4()}",
            _queue_name=settings.ingestion_queue_name,
        )
    except Exception as exc:
        job.status = "failed"
        job.error_message = "Could not enqueue the ingestion job."
        await session.commit()
        raise HTTPException(status_code=503, detail="Ingestion queue is unavailable.") from exc
    return EnsureGraphResponse(status="queued", job_id=job.id)


@router.get("/jobs/{job_id}", response_model=JobResponse, tags=["jobs"])
async def get_ingestion_job(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    job = await session.scalar(
        select(IngestionJob).where(
            IngestionJob.id == job_id,
            IngestionJob.user_id == current_user.id,
        )
    )
    if not job:
        raise HTTPException(status_code=404, detail="Ingestion job not found.")
    return JobResponse(id=job.id, status=job.status, progress=job.progress,
                       graph_id=job.graph_id, error_message=job.error_message)


@router.post("/optimizations", response_model=JobResponse, tags=["optimizations"])
async def create_optimization(
    payload: OptimizationRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    graph = await session.get(RoadGraph, payload.graph_id)
    if not graph or graph.status != "ready":
        raise HTTPException(status_code=409, detail="The requested road graph is not ready.")
    if len(payload.customers) > settings.max_customers_per_optimization:
        raise HTTPException(status_code=413, detail="Customer count exceeds the configured limit.")

    job = OptimizationJob(
        user_id=current_user.id,
        graph_id=graph.id,
        request_payload=payload.model_dump(mode="json"),
    )
    session.add(job)
    await session.commit()
    try:
        await request.app.state.redis.enqueue_job(
            "optimize_route_job", str(job.id), str(graph.id), payload.model_dump(mode="json"),
            _job_id=f"routecraft-optimize-{job.id}",
            _queue_name=settings.optimization_queue_name,
        )
    except Exception as exc:
        job.status = "failed"
        job.error_message = "Could not enqueue the optimization job."
        await session.commit()
        raise HTTPException(status_code=503, detail="Optimization queue is unavailable.") from exc
    return JobResponse(id=job.id, status="queued", progress=0)


@router.get("/optimizations/{job_id}", response_model=OptimizationJobResponse, tags=["optimizations"])
async def get_optimization(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    job = await session.scalar(
        select(OptimizationJob).where(
            OptimizationJob.id == job_id,
            OptimizationJob.user_id == current_user.id,
        )
    )
    if not job:
        raise HTTPException(status_code=404, detail="Optimization job not found.")
    return OptimizationJobResponse(
        id=job.id, status=job.status, progress=job.progress,
        graph_id=job.graph_id, error_message=job.error_message, result=job.result_json,
    )


@router.get("/optimizations/{job_id}/export", tags=["optimizations"])
async def export_optimization(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    job = await session.scalar(
        select(OptimizationJob).where(
            OptimizationJob.id == job_id,
            OptimizationJob.user_id == current_user.id,
        )
    )
    if not job:
        raise HTTPException(status_code=404, detail="Optimization job not found.")
    if job.status != "completed" or not job.result_json:
        raise HTTPException(status_code=409, detail="The optimization result is not ready for export.")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "route_number", "depot_id", "fleet_tier", "stop_order", "customer_id",
        "vehicle_load", "distance_km", "estimated_minutes", "estimated_cost",
    ])
    for route_number, route in enumerate(job.result_json.get("routes", []), start=1):
        stops = route.get("stop_ids", [])
        if not stops:
            writer.writerow([
                route_number, route.get("depot_id"), route.get("fleet_tier"),
                "", "", route.get("load"), route.get("distance_km"),
                route.get("travel_minutes"), route.get("estimated_cost"),
            ])
            continue
        for stop_order, customer_id in enumerate(stops, start=1):
            writer.writerow([
                route_number, route.get("depot_id"), route.get("fleet_tier"),
                stop_order, customer_id, route.get("load"),
                route.get("distance_km"), route.get("travel_minutes"),
                route.get("estimated_cost"),
            ])
    content = output.getvalue()
    output.close()
    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="routecraft-plan-' + str(job.id) + '.csv"'},
    )
