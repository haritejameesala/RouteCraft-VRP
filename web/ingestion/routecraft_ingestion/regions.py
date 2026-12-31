"""Resolve requested geographic areas to the smallest suitable Geofabrik extracts."""

from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
from typing import Any, Iterable

import httpx
from shapely.geometry import Point, box, shape

GEOFABRIK_INDEX_URL = "https://download.geofabrik.de/index-v1.json"


@dataclass(frozen=True)
class BoundingBox:
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float

    def validate(self) -> None:
        if not (-180 <= self.min_lon <= 180 and -180 <= self.max_lon <= 180):
            raise ValueError("Longitude bounds must be between -180 and 180 degrees.")
        if not (-90 <= self.min_lat <= 90 and -90 <= self.max_lat <= 90):
            raise ValueError("Latitude bounds must be between -90 and 90 degrees.")
        if self.min_lon >= self.max_lon or self.min_lat >= self.max_lat:
            raise ValueError("Bounding box minimums must be smaller than maximums.")


@dataclass(frozen=True)
class RegionExtract:
    region_id: str
    name: str
    pbf_url: str
    bounds: tuple[float, float, float, float]


@dataclass(frozen=True)
class RegionSelection:
    requested_bbox: BoundingBox
    extracts: tuple[RegionExtract, ...]


class GeofabrikRegionResolver:
    """Select regional PBF extracts from Geofabrik's published GeoJSON index."""

    def __init__(
        self,
        index_url: str = GEOFABRIK_INDEX_URL,
        timeout: float = 30.0,
        cache_ttl_seconds: int = 6 * 60 * 60,
    ):
        self.index_url = index_url
        self.timeout = timeout
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cached_index: dict[str, Any] | None = None
        self._cached_at = 0.0
        self._cache_lock = threading.Lock()

    def fetch_index(self) -> dict[str, Any]:
        with self._cache_lock:
            if self._cached_index is not None and time.monotonic() - self._cached_at < self.cache_ttl_seconds:
                return self._cached_index
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                response = client.get(self.index_url)
                response.raise_for_status()
                self._cached_index = response.json()
                self._cached_at = time.monotonic()
                return self._cached_index

    def resolve_points(
        self,
        coordinates: Iterable[tuple[float, float]],
        *,
        buffer_km: float = 5.0,
        max_extracts: int = 8,
        index: dict[str, Any] | None = None,
    ) -> RegionSelection:
        points = [(float(lon), float(lat)) for lon, lat in coordinates]
        if not points:
            raise ValueError("At least one depot or customer coordinate is required.")
        for lon, lat in points:
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError("A coordinate is outside valid longitude/latitude bounds.")
        if buffer_km < 0 or buffer_km > 100:
            raise ValueError("buffer_km must be between 0 and 100.")

        mean_lat = sum(lat for _, lat in points) / len(points)
        lat_buffer = buffer_km / 110.574
        lon_scale = max(0.1, abs(math.cos(math.radians(mean_lat))))
        lon_buffer = buffer_km / (111.320 * lon_scale)
        min_lon = max(-180.0, min(lon for lon, _ in points) - lon_buffer)
        max_lon = min(180.0, max(lon for lon, _ in points) + lon_buffer)
        min_lat = max(-90.0, min(lat for _, lat in points) - lat_buffer)
        max_lat = min(90.0, max(lat for _, lat in points) + lat_buffer)
        if min_lon == max_lon:
            min_lon, max_lon = max(-180.0, min_lon - 1e-6), min(180.0, max_lon + 1e-6)
        if min_lat == max_lat:
            min_lat, max_lat = max(-90.0, min_lat - 1e-6), min(90.0, max_lat + 1e-6)
        bbox = BoundingBox(min_lon, min_lat, max_lon, max_lat)
        bbox.validate()
        index_data = index if index is not None else self.fetch_index()
        features = index_data.get("features", [])

        candidates: list[tuple[float, RegionExtract, Any, str | None]] = []
        parent_ids = {
            str(feature.get("properties", {}).get("parent"))
            for feature in features
            if feature.get("properties", {}).get("parent")
        }
        for feature in features:
            properties = feature.get("properties", {})
            urls = properties.get("urls", {})
            region_id = properties.get("id")
            pbf_url = urls.get("pbf")
            geometry = feature.get("geometry")
            if not region_id or not pbf_url or not geometry:
                continue
            if not pbf_url.startswith("https://download.geofabrik.de/"):
                continue
            polygon = shape(geometry)
            if polygon.is_empty or not polygon.is_valid:
                continue
            extract = RegionExtract(
                region_id=str(region_id),
                name=str(properties.get("name", region_id)),
                pbf_url=pbf_url,
                bounds=tuple(float(value) for value in polygon.bounds),
            )
            candidates.append((float(polygon.area), extract, polygon, properties.get("parent")))

        if not candidates:
            raise RuntimeError("Geofabrik index contains no usable PBF extracts.")

        requested = box(bbox.min_lon, bbox.min_lat, bbox.max_lon, bbox.max_lat)
        leaf_candidates = [item for item in candidates if item[1].region_id not in parent_ids]
        pool = leaf_candidates or candidates
        selected: dict[str, RegionExtract] = {
            extract.region_id: extract
            for _, extract, polygon, _ in pool
            if polygon.intersects(requested)
        }

        # A large requested box can intersect many administrative extracts. Prefer
        # point-covering extracts in that case instead of downloading a broad set.
        if len(selected) > max_extracts:
            selected.clear()
        if not selected:
            for lon, lat in points:
                point = Point(lon, lat)
                covering = [item for item in pool if item[2].covers(point)]
                if not covering:
                    raise ValueError(f"No Geofabrik extract covers coordinate ({lon}, {lat}).")
                _, extract, _, _ = min(covering, key=lambda item: item[0])
                selected[extract.region_id] = extract

        if len(selected) > max_extracts:
            raise ValueError(
                f"The requested area requires {len(selected)} extracts; the current limit is {max_extracts}."
            )

        # Confirm that every requested location belongs to at least one selected
        # extract. The buffer may cross water or administrative boundaries.
        selected_polygons = [
            item[2] for item in pool if item[1].region_id in selected
        ]
        for lon, lat in points:
            if not any(polygon.covers(Point(lon, lat)) for polygon in selected_polygons):
                raise ValueError(f"Selected extracts do not cover coordinate ({lon}, {lat}).")

        return RegionSelection(
            requested_bbox=bbox,
            extracts=tuple(sorted(selected.values(), key=lambda item: item.region_id)),
        )
