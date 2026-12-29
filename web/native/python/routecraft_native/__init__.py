"""Python ctypes bindings for the RouteCraft C++17 engine."""

from __future__ import annotations

import ctypes as ct
import os
from pathlib import Path
from typing import Sequence


class NativeEngineError(RuntimeError):
    """Raised when the native RouteCraft API rejects an operation."""


class _NodeInput(ct.Structure):
    _fields_ = [
        ("id", ct.c_int),
        ("x", ct.c_double),
        ("y", ct.c_double),
        ("demand", ct.c_int),
        ("is_depot", ct.c_int),
        ("name", ct.c_char_p),
    ]


class _RoadNodeInput(ct.Structure):
    _fields_ = [
        ("id", ct.c_longlong),
        ("latitude", ct.c_double),
        ("longitude", ct.c_double),
        ("projected_x", ct.c_double),
        ("projected_y", ct.c_double),
    ]


class _RoadEdgeInput(ct.Structure):
    _fields_ = [
        ("from_index", ct.c_size_t),
        ("to_index", ct.c_size_t),
        ("distance_km", ct.c_double),
        ("travel_minutes", ct.c_double),
        ("estimated_cost", ct.c_double),
    ]


class _RouteOutput(ct.Structure):
    _fields_ = [
        ("depot_id", ct.c_int),
        ("fleet_tier", ct.c_int),
        ("stop_count", ct.c_size_t),
        ("stop_ids", ct.POINTER(ct.c_int)),
        ("geometry_point_count", ct.c_size_t),
        ("geometry_lat_lon", ct.POINTER(ct.c_double)),
        ("geometry_segment_count", ct.c_size_t),
        ("geometry_segment_fallback", ct.POINTER(ct.c_ubyte)),
        ("load", ct.c_int),
        ("distance_km", ct.c_double),
        ("travel_minutes", ct.c_double),
        ("estimated_cost", ct.c_double),
        ("objective_score", ct.c_double),
    ]


class _OptimizationOutput(ct.Structure):
    _fields_ = [
        ("route_count", ct.c_size_t),
        ("routes", ct.POINTER(_RouteOutput)),
    ]


def _default_library_candidates() -> list[Path]:
    root = Path(__file__).resolve().parents[3]
    names = ("routecraft.dll", "libroutecraft.so", "libroutecraft.dylib")
    candidates: list[Path] = []
    for name in names:
        candidates.extend(
            [
                root / "build" / "native" / name,
                root / "build" / "native" / "Release" / name,
                root / "web" / "native" / "build" / name,
                root / "web" / "native" / "build" / "Release" / name,
            ]
        )
    return candidates


def _load_library() -> ct.CDLL:
    configured = os.getenv("ROUTECRAFT_NATIVE_LIBRARY")
    candidates = [Path(configured)] if configured else _default_library_candidates()
    for candidate in candidates:
        if candidate.is_file():
            return ct.CDLL(str(candidate))
    searched = ", ".join(str(path) for path in candidates)
    raise NativeEngineError(
        "RouteCraft native library was not found. Build it with CMake or set "
        f"ROUTECRAFT_NATIVE_LIBRARY. Searched: {searched}"
    )


def _configure(lib: ct.CDLL) -> None:
    error_buffer = ct.POINTER(ct.c_char)
    lib.rc_engine_create.argtypes = [error_buffer, ct.c_size_t]
    lib.rc_engine_create.restype = ct.c_void_p
    lib.rc_engine_destroy.argtypes = [ct.c_void_p]
    lib.rc_engine_destroy.restype = None
    lib.rc_engine_set_weights.argtypes = [
        ct.c_void_p, ct.c_double, ct.c_double, ct.c_double,
        error_buffer, ct.c_size_t,
    ]
    lib.rc_engine_set_weights.restype = ct.c_int
    lib.rc_engine_load_graph.argtypes = [
        ct.c_void_p, ct.POINTER(_RoadNodeInput), ct.c_size_t,
        ct.POINTER(_RoadEdgeInput), ct.c_size_t,
        error_buffer, ct.c_size_t,
    ]
    lib.rc_engine_load_graph.restype = ct.c_int
    lib.rc_engine_optimize.argtypes = [
        ct.c_void_p, ct.POINTER(_NodeInput), ct.c_size_t,
        ct.POINTER(_NodeInput), ct.c_size_t,
        ct.c_int, ct.c_int, ct.c_int, ct.c_int,
        ct.POINTER(_OptimizationOutput), error_buffer, ct.c_size_t,
    ]
    lib.rc_engine_optimize.restype = ct.c_int
    lib.rc_optimization_output_free.argtypes = [ct.POINTER(_OptimizationOutput)]
    lib.rc_optimization_output_free.restype = None


def _error_text(buffer: ct.Array[ct.c_char]) -> str:
    return bytes(buffer).split(b"\0", 1)[0].decode("utf-8", errors="replace")


def _check(status: int, buffer: ct.Array[ct.c_char]) -> None:
    if status != 0:
        raise NativeEngineError(_error_text(buffer) or "Native operation failed.")


class NativeEngine:
    """Owns one isolated native optimizer instance."""

    def __init__(self, library: ct.CDLL | None = None) -> None:
        self._lib = library or _load_library()
        _configure(self._lib)
        error = ct.create_string_buffer(1024)
        self._handle = self._lib.rc_engine_create(error, len(error))
        if not self._handle:
            raise NativeEngineError(_error_text(error) or "Could not create native engine.")

    def close(self) -> None:
        if self._handle:
            self._lib.rc_engine_destroy(self._handle)
            self._handle = None

    def __enter__(self) -> "NativeEngine":
        self._ensure_open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _ensure_open(self) -> None:
        if not self._handle:
            raise NativeEngineError("Native engine is closed.")

    def set_weights(self, distance: float, time: float, cost: float) -> None:
        self._ensure_open()
        error = ct.create_string_buffer(1024)
        status = self._lib.rc_engine_set_weights(
            self._handle, distance, time, cost, error, len(error)
        )
        _check(status, error)

    def load_graph(
        self,
        nodes: Sequence[dict],
        edges: Sequence[dict],
    ) -> None:
        self._ensure_open()
        native_nodes = (_RoadNodeInput * len(nodes))(
            *[
                _RoadNodeInput(
                    int(node["id"]), float(node["latitude"]), float(node["longitude"]),
                    float(node["projected_x"]), float(node["projected_y"]),
                )
                for node in nodes
            ]
        )
        native_edges = (_RoadEdgeInput * len(edges))(
            *[
                _RoadEdgeInput(
                    int(edge["from_index"]), int(edge["to_index"]),
                    float(edge["distance_km"]), float(edge["travel_minutes"]),
                    float(edge["estimated_cost"]),
                )
                for edge in edges
            ]
        )
        error = ct.create_string_buffer(1024)
        status = self._lib.rc_engine_load_graph(
            self._handle, native_nodes, len(nodes), native_edges, len(edges),
            error, len(error),
        )
        _check(status, error)

    def load_graph_artifact(self, artifact_path: str | Path) -> None:
        """Load a graph artifact without expanding millions of rows into Python dicts."""
        import numpy as np

        self._ensure_open()
        node_dtype = np.dtype(
            [("id", np.int64), ("lat", np.float64), ("lon", np.float64),
             ("x", np.float64), ("y", np.float64)],
            align=True,
        )
        edge_dtype = np.dtype(
            [("from", np.uintp), ("to", np.uintp), ("km", np.float64),
             ("minutes", np.float64), ("cost", np.float64)],
            align=True,
        )
        with np.load(artifact_path, allow_pickle=False) as archive:
            nodes = np.ascontiguousarray(archive["nodes"], dtype=node_dtype)
            edges = np.ascontiguousarray(archive["edges"], dtype=edge_dtype)

        if nodes.dtype.itemsize != ct.sizeof(_RoadNodeInput):
            raise NativeEngineError("Road graph node layout does not match the native ABI.")
        if edges.dtype.itemsize != ct.sizeof(_RoadEdgeInput):
            raise NativeEngineError("Road graph edge layout does not match the native ABI.")

        node_pointer = ct.cast(nodes.ctypes.data, ct.POINTER(_RoadNodeInput))
        edge_pointer = ct.cast(edges.ctypes.data, ct.POINTER(_RoadEdgeInput))
        error = ct.create_string_buffer(1024)
        status = self._lib.rc_engine_load_graph(
            self._handle,
            node_pointer,
            len(nodes),
            edge_pointer,
            len(edges),
            error,
            len(error),
        )
        _check(status, error)

    def optimize(
        self,
        customers: Sequence[dict],
        depots: Sequence[dict],
        *,
        dedicated_vehicles: int,
        max_adhoc_vehicles: int,
        vehicle_capacity: int,
        use_savings: bool = True,
    ) -> list[dict]:
        self._ensure_open()
        if customers and len(depots) != 1:
            raise NativeEngineError(
                "Native optimizer calls require exactly one depot; use MultiDepotPlanner."
            )
        customer_names = [
            item.get("name", "").encode("utf-8") for item in customers
        ]
        depot_names = [
            item.get("name", "").encode("utf-8") for item in depots
        ]
        native_customers = (_NodeInput * len(customers))(
            *[
                _NodeInput(
                    int(item["id"]), float(item["x"]), float(item["y"]),
                    int(item["demand"]), 0, customer_names[i],
                )
                for i, item in enumerate(customers)
            ]
        )
        native_depots = (_NodeInput * len(depots))(
            *[
                _NodeInput(
                    int(item["id"]), float(item["x"]), float(item["y"]),
                    0, 1, depot_names[i],
                )
                for i, item in enumerate(depots)
            ]
        )

        output = _OptimizationOutput()
        error = ct.create_string_buffer(1024)
        status = self._lib.rc_engine_optimize(
            self._handle, native_customers, len(customers),
            native_depots, len(depots), dedicated_vehicles,
            max_adhoc_vehicles, vehicle_capacity, int(use_savings),
            ct.byref(output), error, len(error),
        )
        _check(status, error)
        try:
            result: list[dict] = []
            for index in range(output.route_count):
                route = output.routes[index]
                result.append(
                    {
                        "depot_id": route.depot_id,
                        "fleet_tier": route.fleet_tier,
                        "stop_ids": [route.stop_ids[i] for i in range(route.stop_count)],
                        "geometry": [
                            [route.geometry_lat_lon[i * 2], route.geometry_lat_lon[i * 2 + 1]]
                            for i in range(route.geometry_point_count)
                        ],
                        "geometry_segments_fallback": [
                            bool(route.geometry_segment_fallback[i])
                            for i in range(route.geometry_segment_count)
                        ],
                        "load": route.load,
                        "distance_km": route.distance_km,
                        "travel_minutes": route.travel_minutes,
                        "estimated_cost": route.estimated_cost,
                        "objective_score": route.objective_score,
                    }
                )
            return result
        finally:
            self._lib.rc_optimization_output_free(ct.byref(output))
