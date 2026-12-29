"""Build a directed weighted delivery-road graph from clipped OSM PBF extracts."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import osmium

ROAD_TYPES = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary",
    "primary_link", "secondary", "secondary_link", "tertiary",
    "tertiary_link", "unclassified", "residential", "living_street", "service",
}
DEFAULT_SPEED_KMH = {
    "motorway": 90.0,
    "trunk": 70.0,
    "primary": 55.0,
    "secondary": 45.0,
    "tertiary": 35.0,
    "residential": 20.0,
    "living_street": 20.0,
}
EARTH_RADIUS_KM = 6371.0
WEB_MERCATOR_LIMIT = 85.05112878


@dataclass(frozen=True)
class GraphNode:
    osm_id: int
    latitude: float
    longitude: float
    projected_x: float
    projected_y: float


@dataclass(frozen=True)
class GraphEdge:
    from_index: int
    to_index: int
    distance_km: float
    travel_minutes: float
    estimated_cost: float


@dataclass(frozen=True)
class RoadGraph:
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    bounds: tuple[float, float, float, float]


def project_lon_lat(longitude: float, latitude: float) -> tuple[float, float]:
    """Project WGS84 coordinates into Web Mercator metres (EPSG:3857)."""
    latitude = max(-WEB_MERCATOR_LIMIT, min(WEB_MERCATOR_LIMIT, latitude))
    x = EARTH_RADIUS_KM * 1000.0 * math.radians(longitude)
    y = EARTH_RADIUS_KM * 1000.0 * math.log(
        math.tan(math.pi / 4.0 + math.radians(latitude) / 2.0)
    )
    return x, y


def geographic_distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = a
    lon2, lat2 = b
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    h = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, h)))


def _speed_kmh(highway: str, raw: str | None) -> float:
    speed = DEFAULT_SPEED_KMH.get(highway, 30.0)
    if raw:
        match = re.search(r"(\d+(?:\.\d+)?)", raw)
        if match:
            speed = float(match.group(1))
            if "mph" in raw.lower():
                speed *= 1.60934
    return max(5.0, min(120.0, speed))


class _RoadHandler(osmium.SimpleHandler):
    def __init__(self) -> None:
        super().__init__()
        self.coordinates: dict[int, tuple[float, float]] = {}
        self.directed_edges: dict[tuple[int, int], tuple[float, float, float]] = {}

    def way(self, way: Any) -> None:
        tags = way.tags
        highway = tags.get("highway")
        if highway not in ROAD_TYPES or tags.get("access") == "no" or tags.get("motor_vehicle") == "no":
            return

        refs: list[tuple[int, float, float]] = []
        for node_ref in way.nodes:
            if not node_ref.location.valid():
                continue
            lon, lat = float(node_ref.location.lon), float(node_ref.location.lat)
            refs.append((int(node_ref.ref), lat, lon))
        if len(refs) < 2:
            return

        speed = _speed_kmh(highway, tags.get("maxspeed"))
        oneway = tags.get("oneway", "").lower()
        is_roundabout = tags.get("junction") == "roundabout"
        one_direction = oneway in {"yes", "1", "-1", "true"} or is_roundabout
        reverse = oneway == "-1"
        toll_cost = 20.0 if tags.get("toll") == "yes" else 0.0

        for left, right in zip(refs, refs[1:]):
            left_id, left_lat, left_lon = left
            right_id, right_lat, right_lon = right
            distance = geographic_distance_km((left_lon, left_lat), (right_lon, right_lat))
            if distance <= 0.0:
                continue
            minutes = distance / speed * 60.0
            cost = distance * 12.0 + toll_cost
            self.coordinates[left_id] = (left_lat, left_lon)
            self.coordinates[right_id] = (right_lat, right_lon)

            if reverse:
                self.directed_edges[(right_id, left_id)] = (distance, minutes, cost)
            else:
                self.directed_edges[(left_id, right_id)] = (distance, minutes, cost)
                if not one_direction:
                    self.directed_edges[(right_id, left_id)] = (distance, minutes, cost)


def build_graph(pbf_paths: list[str]) -> RoadGraph:
    if not pbf_paths:
        raise ValueError("At least one clipped PBF file is required.")
    handler = _RoadHandler()
    for path in pbf_paths:
        handler.apply_file(path, locations=True)

    if not handler.directed_edges:
        raise ValueError("No routable road edges were found in the selected OSM extracts.")

    used_ids = sorted({node_id for edge in handler.directed_edges for node_id in edge})
    id_to_index = {node_id: index for index, node_id in enumerate(used_ids)}
    nodes: list[GraphNode] = []
    for node_id in used_ids:
        lat, lon = handler.coordinates[node_id]
        x, y = project_lon_lat(lon, lat)
        nodes.append(GraphNode(node_id, lat, lon, x, y))

    edges = [
        GraphEdge(id_to_index[source], id_to_index[target], *metrics)
        for (source, target), metrics in handler.directed_edges.items()
    ]
    min_lon = min(node.longitude for node in nodes)
    min_lat = min(node.latitude for node in nodes)
    max_lon = max(node.longitude for node in nodes)
    max_lat = max(node.latitude for node in nodes)
    return RoadGraph(tuple(nodes), tuple(edges), (min_lon, min_lat, max_lon, max_lat))
