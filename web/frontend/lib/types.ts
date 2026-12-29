export type Location = {
  id: number;
  name: string;
  latitude: number;
  longitude: number;
  demand: number;
};

export type Depot = Location & {
  dedicated_vehicles: number;
  max_adhoc_vehicles: number;
};

export type RouteResult = {
  depot_id: number;
  fleet_tier: number;
  stop_ids: number[];
  geometry: [number, number][];
  geometry_segments_fallback: boolean[];
  load: number;
  distance_km: number;
  travel_minutes: number;
  estimated_cost: number;
  objective_score: number;
};

export type OptimizationResult = {
  routes: RouteResult[];
  route_count: number;
  served_customers: number;
  total_distance_km: number;
  total_estimated_minutes: number;
  total_estimated_cost: number;
  has_virtual_routes: boolean;
  metrics_are_estimates: boolean;
};
