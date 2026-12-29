import pytest

from app.services.multi_depot_planner import MultiDepotPlanner


class FakeNative:
    def __init__(self):
        self.calls = []

    def optimize(self, customers, depots, *, dedicated_vehicles,
                 max_adhoc_vehicles, vehicle_capacity, use_savings):
        assert len(depots) == 1
        depot = depots[0]
        self.calls.append({
            "depot_id": depot["id"],
            "dedicated": dedicated_vehicles,
            "adhoc": max_adhoc_vehicles,
        })
        if not customers:
            return []
        routes = []
        chunks = [
            customers[index:index + vehicle_capacity]
            for index in range(0, len(customers), vehicle_capacity)
        ]
        for index, chunk in enumerate(chunks):
            tier = 0 if index < dedicated_vehicles else (
                1 if index < dedicated_vehicles + max_adhoc_vehicles else 2
            )
            routes.append({
                "depot_id": depot["id"],
                "fleet_tier": tier,
                "stop_ids": [item["id"] for item in chunk],
                "load": sum(item["demand"] for item in chunk),
                "objective_score": float(len(chunk)),
                "distance_km": float(len(chunk)),
                "travel_minutes": float(len(chunk)),
                "estimated_cost": float(len(chunk)),
                "geometry": [],
            })
        return routes


def test_planner_calls_native_engine_once_per_depot_with_local_fleet():
    native = FakeNative()
    planner = MultiDepotPlanner(native)
    depots = [
        {"id": 10, "name": "A", "x": 0.0, "y": 0.0,
         "dedicated_vehicles": 1, "max_adhoc_vehicles": 0},
        {"id": 20, "name": "B", "x": 100.0, "y": 0.0,
         "dedicated_vehicles": 2, "max_adhoc_vehicles": 1},
    ]
    customers = [
        {"id": 1, "x": 1.0, "y": 0.0, "demand": 2},
        {"id": 2, "x": 99.0, "y": 0.0, "demand": 3},
    ]

    routes = planner.optimize(customers, depots, capacity=5, use_savings=True)

    assert {route["depot_id"] for route in routes} == {10, 20}
    assert any(call["depot_id"] == 10 and call["dedicated"] == 1 and call["adhoc"] == 0 for call in native.calls)
    assert any(call["depot_id"] == 20 and call["dedicated"] == 2 and call["adhoc"] == 1 for call in native.calls)


def test_planner_rejects_customer_demand_above_capacity():
    planner = MultiDepotPlanner(FakeNative())
    with pytest.raises(ValueError, match="exceeds vehicle capacity"):
        planner.optimize(
            [{"id": 1, "x": 0, "y": 0, "demand": 6}],
            [{"id": 10, "x": 0, "y": 0, "dedicated_vehicles": 1, "max_adhoc_vehicles": 0}],
            capacity=5,
            use_savings=True,
        )
