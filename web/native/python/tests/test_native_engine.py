import numpy as np
import pytest

from routecraft_native import NativeEngine, NativeEngineError


def _small_bidirectional_graph():
    nodes = [
        {"id": 101, "latitude": 13.0, "longitude": 80.0, "projected_x": 0.0, "projected_y": 0.0},
        {"id": 102, "latitude": 13.001, "longitude": 80.001, "projected_x": 1.0, "projected_y": 0.0},
        {"id": 103, "latitude": 13.002, "longitude": 80.002, "projected_x": 2.0, "projected_y": 0.0},
    ]
    edges = []
    for left, right in ((0, 1), (1, 2)):
        edges.extend(
            [
                {"from_index": left, "to_index": right, "distance_km": 1.0, "travel_minutes": 2.0, "estimated_cost": 1.0},
                {"from_index": right, "to_index": left, "distance_km": 1.0, "travel_minutes": 2.0, "estimated_cost": 1.0},
            ]
        )
    return nodes, edges


def test_native_engine_optimizes_and_returns_route_metrics():
    nodes, edges = _small_bidirectional_graph()
    with NativeEngine() as engine:
        engine.load_graph(nodes, edges)
        routes = engine.optimize(
            customers=[
                {"id": 1, "x": 1.0, "y": 0.0, "demand": 3, "name": "Customer 1"},
                {"id": 2, "x": 2.0, "y": 0.0, "demand": 4, "name": "Customer 2"},
            ],
            depots=[{"id": 10, "x": 0.0, "y": 0.0, "name": "Depot A"}],
            dedicated_vehicles=1,
            max_adhoc_vehicles=0,
            vehicle_capacity=10,
        )

    assert len(routes) == 1
    assert routes[0]["depot_id"] == 10
    assert set(routes[0]["stop_ids"]) == {1, 2}
    assert routes[0]["load"] == 7
    assert routes[0]["distance_km"] > 0
    assert routes[0]["travel_minutes"] > 0
    assert len(routes[0]["geometry"]) >= 2
    assert routes[0]["geometry"][0] == [13.0, 80.0]
    assert len(routes[0]["geometry_segments_fallback"]) == len(routes[0]["geometry"]) - 1
    assert not any(routes[0]["geometry_segments_fallback"])


def test_native_engine_rejects_invalid_weights():
    with NativeEngine() as engine:
        with pytest.raises(NativeEngineError, match="positive"):
            engine.set_weights(0.0, 0.0, 0.0)


def test_native_engine_rejects_customer_without_depot():
    with NativeEngine() as engine:
        with pytest.raises(NativeEngineError, match="exactly one depot"):
            engine.optimize(
                customers=[{"id": 1, "x": 0.0, "y": 0.0, "demand": 1}],
                depots=[],
                dedicated_vehicles=1,
                max_adhoc_vehicles=0,
                vehicle_capacity=5,
            )


def test_native_engine_preserves_disconnected_components_and_marks_fallback():
    nodes = [
        {"id": 101, "latitude": 13.0, "longitude": 80.0, "projected_x": 0.0, "projected_y": 0.0},
        {"id": 102, "latitude": 13.001, "longitude": 80.001, "projected_x": 1.0, "projected_y": 0.0},
        {"id": 201, "latitude": 13.1, "longitude": 80.1, "projected_x": 100.0, "projected_y": 0.0},
        {"id": 202, "latitude": 13.101, "longitude": 80.101, "projected_x": 101.0, "projected_y": 0.0},
    ]
    edges = [
        {"from_index": 0, "to_index": 1, "distance_km": 1.0, "travel_minutes": 2.0, "estimated_cost": 1.0},
        {"from_index": 1, "to_index": 0, "distance_km": 1.0, "travel_minutes": 2.0, "estimated_cost": 1.0},
        {"from_index": 2, "to_index": 3, "distance_km": 1.0, "travel_minutes": 2.0, "estimated_cost": 1.0},
        {"from_index": 3, "to_index": 2, "distance_km": 1.0, "travel_minutes": 2.0, "estimated_cost": 1.0},
    ]
    with NativeEngine() as engine:
        engine.load_graph(nodes, edges)
        routes = engine.optimize(
            customers=[{"id": 1, "x": 100.0, "y": 0.0, "demand": 2}],
            depots=[{"id": 10, "x": 0.0, "y": 0.0}],
            dedicated_vehicles=1,
            max_adhoc_vehicles=0,
            vehicle_capacity=5,
        )

    assert len(routes) == 1
    assert routes[0]["geometry_segments_fallback"]
    assert all(routes[0]["geometry_segments_fallback"])


def test_native_engine_loads_compact_graph_artifact_without_dict_conversion(tmp_path):
    node_dtype = np.dtype(
        [("id", "<i8"), ("lat", "<f8"), ("lon", "<f8"), ("x", "<f8"), ("y", "<f8")]
    )
    edge_dtype = np.dtype(
        [("from", "<u8"), ("to", "<u8"), ("km", "<f8"), ("minutes", "<f8"), ("cost", "<f8")]
    )
    nodes = np.array(
        [
            (101, 13.0, 80.0, 0.0, 0.0),
            (102, 13.001, 80.001, 1.0, 0.0),
        ],
        dtype=node_dtype,
    )
    edges = np.array(
        [
            (0, 1, 1.0, 2.0, 1.0),
            (1, 0, 1.0, 2.0, 1.0),
        ],
        dtype=edge_dtype,
    )
    artifact = tmp_path / "tiny-graph.npz"
    np.savez_compressed(artifact, nodes=nodes, edges=edges)

    with NativeEngine() as engine:
        engine.load_graph_artifact(artifact)
        routes = engine.optimize(
            customers=[{"id": 1, "x": 1.0, "y": 0.0, "demand": 2}],
            depots=[{"id": 10, "x": 0.0, "y": 0.0}],
            dedicated_vehicles=1,
            max_adhoc_vehicles=0,
            vehicle_capacity=5,
        )

    assert len(routes) == 1
    assert routes[0]["distance_km"] > 0
