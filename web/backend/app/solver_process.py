from __future__ import annotations

import argparse
import json
from pathlib import Path

from routecraft_native import NativeEngine
from routecraft_ingestion.graph_builder import project_lon_lat


def solve(graph_path: Path, payload_path: Path) -> dict:
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    with NativeEngine() as native:
        native.load_graph_artifact(str(graph_path))
        weights = payload["weights"]
        total = weights["distance"] + weights["time"] + weights["cost"]
        if total <= 0:
            raise ValueError("At least one objective weight must be positive.")
        native.set_weights(weights["distance"] / total, weights["time"] / total, weights["cost"] / total)
        customers = []
        for item in payload["customers"]:
            x, y = project_lon_lat(item["longitude"], item["latitude"])
            customers.append({"id": item["id"], "name": item["name"], "x": x, "y": y, "demand": item["demand"]})
        depots = []
        for item in payload["depots"]:
            x, y = project_lon_lat(item["longitude"], item["latitude"])
            depots.append({"id": item["id"], "name": item["name"], "x": x, "y": y,
                "dedicated_vehicles": item["dedicated_vehicles"], "max_adhoc_vehicles": item["max_adhoc_vehicles"]})
        from app.services.multi_depot_planner import MultiDepotPlanner
        routes = MultiDepotPlanner(native).optimize(
            customers, depots, capacity=payload["fleet"]["vehicle_capacity"],
            use_savings=payload["algorithm"] == "savings")
    coords = {item["id"]: [item["latitude"], item["longitude"]] for item in payload["customers"] + payload["depots"]}
    for route in routes:
        if not route["geometry"]:
            depot = coords[route["depot_id"]]
            route["geometry"] = [depot] + [coords[cid] for cid in route["stop_ids"]] + [depot]
            route["geometry_segments_fallback"] = [True] * (len(route["geometry"]) - 1)
    return {"routes": routes, "route_count": len(routes),
        "served_customers": sum(len(r["stop_ids"]) for r in routes),
        "total_distance_km": sum(r["distance_km"] for r in routes),
        "total_estimated_minutes": sum(r["travel_minutes"] for r in routes),
        "total_estimated_cost": sum(r["estimated_cost"] for r in routes),
        "has_virtual_routes": any(r["fleet_tier"] == 2 for r in routes), "metrics_are_estimates": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph", required=True, type=Path)
    parser.add_argument("--payload", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(solve(args.graph, args.payload), separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
