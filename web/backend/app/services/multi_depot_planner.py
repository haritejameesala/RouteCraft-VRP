"""Python orchestration that preserves the desktop bridge's multi-depot policy."""

from __future__ import annotations

import math
from typing import Protocol


DEPOT_LOAD_ALPHA = 0.5
ADHOC_ROUTE_PENALTY = 100.0
VIRTUAL_DEMAND_PENALTY = 100000.0


class NativeOptimizer(Protocol):
    def optimize(
        self,
        customers: list[dict],
        depots: list[dict],
        *,
        dedicated_vehicles: int,
        max_adhoc_vehicles: int,
        vehicle_capacity: int,
        use_savings: bool,
    ) -> list[dict]: ...


class MultiDepotPlanner:
    """Coordinate depot assignment while delegating route algorithms to C++."""

    def __init__(self, native: NativeOptimizer):
        self.native = native

    def optimize(
        self,
        customers: list[dict],
        depots: list[dict],
        *,
        capacity: int,
        use_savings: bool,
    ) -> list[dict]:
        if customers and not depots:
            raise ValueError("At least one depot is required.")
        if customers and capacity <= 0:
            raise ValueError("Vehicle capacity must be positive.")
        if not customers:
            return []
        if any(customer["demand"] > capacity for customer in customers):
            raise ValueError("A customer demand exceeds vehicle capacity.")

        first_clusters = self._initial_clusters(customers, depots, capacity)
        first_pass = self._run_depot_pipeline(first_clusters, depots, capacity, use_savings)

        alternative_clusters = [list(cluster) for cluster in first_clusters]
        changed = self._apply_bottleneck_feedback(
            alternative_clusters, first_pass, depots, capacity
        )
        if not changed:
            return first_pass

        second_pass = self._run_depot_pipeline(
            alternative_clusters, depots, capacity, use_savings
        )
        if self._solution_objective(second_pass) + 1e-9 < self._solution_objective(first_pass):
            return second_pass
        return first_pass

    def _optimize_depot(
        self,
        customers: list[dict],
        depot: dict,
        capacity: int,
        use_savings: bool,
        *,
        dedicated_only: bool = False,
    ) -> list[dict]:
        return self.native.optimize(
            customers,
            [depot],
            dedicated_vehicles=depot["dedicated_vehicles"],
            max_adhoc_vehicles=0 if dedicated_only else depot["max_adhoc_vehicles"],
            vehicle_capacity=capacity,
            use_savings=use_savings,
        )

    def _initial_clusters(
        self, customers: list[dict], depots: list[dict], capacity: int
    ) -> list[list[dict]]:
        clusters: list[list[dict]] = [[] for _ in depots]
        assigned_demand = [0.0] * len(depots)
        for customer in customers:
            best_index = 0
            best_cost = math.inf
            for index, depot in enumerate(depots):
                distance = math.hypot(customer["x"] - depot["x"], customer["y"] - depot["y"])
                total_capacity = (
                    depot["dedicated_vehicles"] + depot["max_adhoc_vehicles"]
                ) * capacity
                utilization = assigned_demand[index] / total_capacity if total_capacity > 0 else 1.0
                load_factor = 1.0 + DEPOT_LOAD_ALPHA * utilization if total_capacity > 0 else 1e6
                assignment_cost = distance * load_factor
                if assignment_cost < best_cost:
                    best_cost = assignment_cost
                    best_index = index
            clusters[best_index].append(customer)
            assigned_demand[best_index] += customer["demand"]
        return clusters

    def _build_depot_plans(
        self,
        clusters: list[list[dict]],
        depots: list[dict],
        capacity: int,
        use_savings: bool,
        *,
        dedicated_only: bool,
    ) -> list[list[dict]]:
        return [
            self._optimize_depot(
                list(clusters[index]),
                depot,
                capacity,
                use_savings,
                dedicated_only=dedicated_only,
            )
            for index, depot in enumerate(depots)
        ]

    def _run_depot_pipeline(
        self,
        source_clusters: list[list[dict]],
        depots: list[dict],
        capacity: int,
        use_savings: bool,
    ) -> list[dict]:
        clusters = [list(cluster) for cluster in source_clusters]

        dedicated_plans = self._build_depot_plans(
            clusters, depots, capacity, use_savings, dedicated_only=True
        )
        self._reassign_virtual_customers(
            clusters, dedicated_plans, depots, capacity, use_savings, dedicated_only=True
        )

        full_plans = self._build_depot_plans(
            clusters, depots, capacity, use_savings, dedicated_only=False
        )
        self._reassign_virtual_customers(
            clusters, full_plans, depots, capacity, use_savings, dedicated_only=False
        )
        full_plans = self._build_depot_plans(
            clusters, depots, capacity, use_savings, dedicated_only=False
        )
        return [route for depot_routes in full_plans for route in depot_routes]

    @staticmethod
    def _plan_score(routes: list[dict]) -> float:
        return sum(route["objective_score"] for route in routes)

    @staticmethod
    def _has_virtual_routes(routes: list[dict]) -> bool:
        return any(route["fleet_tier"] == 2 for route in routes)

    def _reassign_virtual_customers(
        self,
        clusters: list[list[dict]],
        plans: list[list[dict]],
        depots: list[dict],
        capacity: int,
        use_savings: bool,
        *,
        dedicated_only: bool,
    ) -> None:
        max_moves = sum(len(cluster) for cluster in clusters)
        for _ in range(max_moves):
            source_index = -1
            overflow_customer = None
            farthest_home_distance = -1.0
            for index, routes in enumerate(plans):
                source_depot = depots[index]
                for route in routes:
                    if route["fleet_tier"] != 2:
                        continue
                    for customer_id in route["stop_ids"]:
                        customer = next(
                            item for item in clusters[index] if item["id"] == customer_id
                        )
                        distance_squared = (
                            (customer["x"] - source_depot["x"]) ** 2
                            + (customer["y"] - source_depot["y"]) ** 2
                        )
                        if distance_squared > farthest_home_distance:
                            farthest_home_distance = distance_squared
                            source_index = index
                            overflow_customer = customer
            if overflow_customer is None:
                return

            best_target = -1
            best_increment = math.inf
            for target_index, depot in enumerate(depots):
                if target_index == source_index:
                    continue
                dedicated = depot["dedicated_vehicles"]
                adhoc = 0 if dedicated_only else depot["max_adhoc_vehicles"]
                if dedicated + adhoc == 0:
                    continue
                candidate_cluster = list(clusters[target_index]) + [overflow_customer]
                candidate_plan = self._optimize_depot(
                    candidate_cluster, depot, capacity, use_savings,
                    dedicated_only=dedicated_only,
                )
                if self._has_virtual_routes(candidate_plan):
                    continue
                increment = self._plan_score(candidate_plan) - self._plan_score(plans[target_index])
                proximity = math.hypot(
                    overflow_customer["x"] - depot["x"],
                    overflow_customer["y"] - depot["y"],
                )
                increment += proximity * 1e-6
                if increment < best_increment:
                    best_increment = increment
                    best_target = target_index

            if best_target < 0:
                return

            clusters[source_index].remove(overflow_customer)
            clusters[best_target].append(overflow_customer)
            source_depot = depots[source_index]
            target_depot = depots[best_target]
            plans[source_index] = self._optimize_depot(
                clusters[source_index], source_depot, capacity, use_savings,
                dedicated_only=dedicated_only,
            )
            plans[best_target] = self._optimize_depot(
                clusters[best_target], target_depot, capacity, use_savings,
                dedicated_only=dedicated_only,
            )

    @staticmethod
    def _customer_tier(customer_id: int, routes: list[dict]) -> int:
        return max(
            (route["fleet_tier"] for route in routes if customer_id in route["stop_ids"]),
            default=0,
        )

    @staticmethod
    def _distance_from_assigned_depot(
        customer: dict, routes: list[dict], depots: list[dict]
    ) -> float:
        depot_by_id = {depot["id"]: depot for depot in depots}
        for route in routes:
            if customer["id"] in route["stop_ids"]:
                depot = depot_by_id[route["depot_id"]]
                return math.hypot(
                    customer["x"] - depot["x"], customer["y"] - depot["y"]
                )
        return 0.0

    def _apply_bottleneck_feedback(
        self,
        clusters: list[list[dict]],
        routes: list[dict],
        depots: list[dict],
        capacity: int,
    ) -> bool:
        customer_by_id = {customer["id"]: customer for cluster in clusters for customer in cluster}
        candidate_ids: list[int] = []
        for route in routes:
            if route["fleet_tier"] == 0:
                continue
            for customer_id in route["stop_ids"]:
                if customer_id not in candidate_ids:
                    candidate_ids.append(customer_id)
        if not candidate_ids:
            return False

        candidate_ids.sort(
            key=lambda customer_id: (
                self._customer_tier(customer_id, routes),
                self._distance_from_assigned_depot(customer_by_id[customer_id], routes, depots),
            ),
            reverse=True,
        )
        move_limit = max(1, (len(candidate_ids) + 2) // 3)
        changed = False

        for customer_id in candidate_ids[:move_limit]:
            customer = customer_by_id[customer_id]
            source_index = next(
                (index for index, cluster in enumerate(clusters) if customer in cluster),
                -1,
            )
            if source_index < 0:
                continue

            loads = [sum(item["demand"] for item in cluster) for cluster in clusters]
            best_target = -1
            best_cost = math.inf
            for index, depot in enumerate(depots):
                if index == source_index:
                    continue
                total_capacity = (
                    depot["dedicated_vehicles"] + depot["max_adhoc_vehicles"]
                ) * capacity
                if total_capacity <= 0 or loads[index] + customer["demand"] > total_capacity:
                    continue
                distance = math.hypot(customer["x"] - depot["x"], customer["y"] - depot["y"])
                cost = distance * (1.0 + DEPOT_LOAD_ALPHA * loads[index] / total_capacity)
                if cost < best_cost:
                    best_cost = cost
                    best_target = index
            if best_target >= 0:
                clusters[source_index].remove(customer)
                clusters[best_target].append(customer)
                changed = True
        return changed

    @staticmethod
    def _solution_objective(routes: list[dict]) -> float:
        objective = 0.0
        for route in routes:
            objective += route["objective_score"]
            if route["fleet_tier"] == 1:
                objective += ADHOC_ROUTE_PENALTY
            elif route["fleet_tier"] == 2:
                objective += VIRTUAL_DEMAND_PENALTY * max(1, route["load"])
        return objective
