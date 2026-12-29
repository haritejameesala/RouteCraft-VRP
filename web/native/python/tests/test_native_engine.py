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
