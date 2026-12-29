import uuid

import pytest
from pydantic import ValidationError

from app.schemas import OptimizationRequest, WeightsInput


def test_optimization_request_accepts_valid_multi_depot_input():
    request = OptimizationRequest.model_validate({
        "graph_id": str(uuid.uuid4()),
        "customers": [
            {"id": 1, "name": "C1", "latitude": 13.0, "longitude": 80.0, "demand": 4}
        ],
        "depots": [
            {"id": 10, "name": "Depot A", "latitude": 13.1, "longitude": 80.1,
             "dedicated_vehicles": 1, "max_adhoc_vehicles": 1}
        ],
        "fleet": {"vehicle_capacity": 10},
        "algorithm": "savings",
    })

    assert request.algorithm == "savings"
    assert request.customers[0].demand == 4


def test_optimization_request_rejects_customer_demand_above_capacity():
    with pytest.raises(ValidationError, match="exceeds vehicle capacity"):
        OptimizationRequest.model_validate({
            "graph_id": str(uuid.uuid4()),
            "customers": [{"id": 1, "latitude": 13.0, "longitude": 80.0, "demand": 11}],
            "depots": [{"id": 10, "latitude": 13.1, "longitude": 80.1,
                        "dedicated_vehicles": 1, "max_adhoc_vehicles": 0}],
            "fleet": {"vehicle_capacity": 10},
        })


def test_optimization_request_rejects_overlapping_depot_customer_ids():
    with pytest.raises(ValidationError, match="must not overlap"):
        OptimizationRequest.model_validate({
            "graph_id": str(uuid.uuid4()),
            "customers": [{"id": 10, "latitude": 13.0, "longitude": 80.0, "demand": 1}],
            "depots": [{"id": 10, "latitude": 13.1, "longitude": 80.1,
                        "dedicated_vehicles": 1, "max_adhoc_vehicles": 0}],
            "fleet": {"vehicle_capacity": 10},
        })


def test_weights_must_have_a_positive_total():
    with pytest.raises(ValidationError, match="positive"):
        WeightsInput(distance=0, time=0, cost=0)
