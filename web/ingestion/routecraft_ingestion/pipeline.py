"""Download, clip and prepare regional OSM PBF extracts for graph construction."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .graph_builder import RoadGraph, build_graph
from .regions import BoundingBox, RegionSelection

ALLOWED_DOWNLOAD_HOSTS = {"download.geofabrik.de"}


class IngestionError(RuntimeError):
    """Raised when an OSM region cannot be prepared safely."""


def _validate_provider_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_DOWNLOAD_HOSTS:
        raise IngestionError("Refusing a PBF URL outside the approved Geofabrik download host.")


def _download_pbf(url: str, destination: Path, max_bytes: int) -> str:
    _validate_provider_url(url)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with httpx.stream("GET", url, timeout=httpx.Timeout(60.0, read=300.0), follow_redirects=True) as response:
            response.raise_for_status()
            final_host = urlparse(str(response.url)).hostname
            if final_host not in ALLOWED_DOWNLOAD_HOSTS:
                raise IngestionError("PBF download redirected outside the approved provider host.")
            with temporary.open("wb") as output:
                for chunk in response.iter_bytes(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise IngestionError("PBF download exceeded the configured size limit.")
                    digest.update(chunk)
                    output.write(chunk)
        if size == 0:
            raise IngestionError("The provider returned an empty PBF file.")
        os.replace(temporary, destination)
        return digest.hexdigest(), size
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _run_osmium(args: list[str], timeout_seconds: int) -> None:
    try:
        subprocess.run(
            ["osmium", *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as exc:
        raise IngestionError("osmium-tool is not installed in the ingestion worker.") from exc
    except subprocess.TimeoutExpired as exc:
        raise IngestionError("OSM extraction exceeded its time limit.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "osmium-tool failed.")[-2000:]
        raise IngestionError(detail) from exc


def _clip_extract(source: Path, destination: Path, bbox: BoundingBox, timeout_seconds: int) -> None:
    bbox_arg = f"{bbox.min_lon},{bbox.min_lat},{bbox.max_lon},{bbox.max_lat}"
    _run_osmium(
        ["extract", "--bbox", bbox_arg, "--strategy", "complete_ways", "--overwrite", "-o", str(destination), str(source)],
        timeout_seconds,
    )


def ingest_selection(
    selection: RegionSelection,
    work_dir: str | Path,
    *,
    max_download_bytes: int = 8 * 1024**3,
    command_timeout_seconds: int = 1800,
) -> tuple[RoadGraph, dict]:
    """Prepare all selected regional extracts and build a merged in-memory graph.

    The worker should call this function in a dedicated process. It performs
    blocking network and subprocess I/O and can consume substantial memory.
    """
    root = Path(work_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    downloads = root / "downloads"
    clips = root / "clips"
    downloads.mkdir(exist_ok=True)
    clips.mkdir(exist_ok=True)

    clipped_paths: list[str] = []
    source_records: list[dict] = []
    total_downloaded = 0
    for extract in selection.extracts:
        safe_id = "".join(char for char in extract.region_id if char.isalnum() or char in "-_ ").replace(" ", "_")
        source_path = downloads / f"{safe_id}.osm.pbf"
        clipped_path = clips / f"{safe_id}.clipped.osm.pbf"
        remaining_bytes = max_download_bytes - total_downloaded
        if remaining_bytes <= 0:
            raise IngestionError("Selected extracts exceeded the total download-size limit.")
        checksum, downloaded_bytes = _download_pbf(extract.pbf_url, source_path, remaining_bytes)
        total_downloaded += downloaded_bytes
        _clip_extract(source_path, clipped_path, selection.requested_bbox, command_timeout_seconds)
        clipped_paths.append(str(clipped_path))
        source_records.append({
            "region_id": extract.region_id,
            "region_name": extract.name,
            "source_url": extract.pbf_url,
            "download_sha256": checksum,
        })

    graph = build_graph(clipped_paths)
    metadata = {
        "graph_schema_version": 1,
        "source_provider": "Geofabrik",
        "source_regions": source_records,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "requested_bbox": asdict(selection.requested_bbox),
        "actual_graph_bounds": graph.bounds,
        "node_count": len(graph.nodes),
        "directed_edge_count": len(graph.edges),
        "projection": "EPSG:3857",
        "speed_and_cost_model": "RouteCraft desktop-compatible defaults; estimated, not live traffic or actual fuel cost",
    }
    return graph, metadata


def save_graph_artifact(graph: RoadGraph, metadata: dict, destination: str | Path) -> dict:
    """Write graph arrays and metadata atomically as a compressed NumPy archive."""
    import numpy as np

    target = Path(destination).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")

    node_array = np.asarray(
        [(n.osm_id, n.latitude, n.longitude, n.projected_x, n.projected_y) for n in graph.nodes],
        dtype=[("id", "<i8"), ("lat", "<f8"), ("lon", "<f8"), ("x", "<f8"), ("y", "<f8")],
    )
    edge_array = np.asarray(
        [(e.from_index, e.to_index, e.distance_km, e.travel_minutes, e.estimated_cost) for e in graph.edges],
        dtype=[("from", "<u8"), ("to", "<u8"), ("km", "<f8"), ("minutes", "<f8"), ("cost", "<f8")],
    )
    with temporary.open("wb") as stream:
        np.savez_compressed(stream, nodes=node_array, edges=edge_array)
    os.replace(temporary, target)

    metadata_path = target.with_suffix(target.suffix + ".json")
    metadata_temp = metadata_path.with_suffix(metadata_path.suffix + ".tmp")
    metadata_temp.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    os.replace(metadata_temp, metadata_path)
    digest = hashlib.sha256()
    with target.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "artifact_path": str(target),
        "metadata_path": str(metadata_path),
        "sha256": digest.hexdigest(),
        "node_count": len(graph.nodes),
        "directed_edge_count": len(graph.edges),
    }
