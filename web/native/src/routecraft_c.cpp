#include "routecraft_c.h"
#include "RouteOptimizer.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <exception>
#include <memory>
#include <string>
#include <unordered_set>
#include <vector>

struct rc_engine {
    dsa::HashMap<long long, std::shared_ptr<RoadNode>> road_nodes;
    RouteOptimizer optimizer;
    rc_engine() : optimizer(road_nodes) {}
};

namespace {
void write_error(char* out, size_t capacity, const char* message) {
    if (!out || capacity == 0) return;
    const char* value = message ? message : "Unknown native error.";
    std::strncpy(out, value, capacity - 1);
    out[capacity - 1] = '\0';
}
int fail(char* out, size_t capacity, const char* message) {
    write_error(out, capacity, message);
    return 1;
}
bool is_finite_number(double value) { return std::isfinite(value); }
void reset_output(rc_optimization_output* output) {
    if (output) { output->route_count = 0; output->routes = nullptr; }
}
std::shared_ptr<Node> make_node(const rc_node_input& input) {
    return std::make_shared<Node>(input.id,
        input.name ? std::string(input.name) : std::string{},
        input.x, input.y, input.demand, input.is_depot != 0);
}
}

extern "C" {

rc_engine* rc_engine_create(char* error, size_t capacity) {
    try {
        if (error && capacity) error[0] = '\0';
        return new rc_engine();
    } catch (const std::exception& ex) {
        write_error(error, capacity, ex.what());
    } catch (...) {
        write_error(error, capacity, "Failed to create native engine.");
    }
    return nullptr;
}

void rc_engine_destroy(rc_engine* engine) { delete engine; }

int rc_engine_set_weights(rc_engine* engine, double distance, double time,
                          double cost, char* error, size_t capacity) {
    if (!engine) return fail(error, capacity, "Native engine is null.");
    if (!is_finite_number(distance) || !is_finite_number(time) || !is_finite_number(cost) ||
        distance < 0 || time < 0 || cost < 0)
        return fail(error, capacity, "Weights must be finite and non-negative.");
    const double total = distance + time + cost;
    if (!is_finite_number(total) || total <= 0)
        return fail(error, capacity, "At least one objective weight must be positive.");
    try {
        engine->optimizer.setWeights(distance / total, time / total, cost / total);
        return 0;
    } catch (const std::exception& ex) {
        return fail(error, capacity, ex.what());
    } catch (...) {
        return fail(error, capacity, "Failed to update objective weights.");
    }
}

int rc_engine_load_graph(rc_engine* engine, const rc_road_node_input* nodes,
                         size_t node_count, const rc_road_edge_input* edges,
                         size_t edge_count, char* error, size_t capacity) {
    if (!engine) return fail(error, capacity, "Native engine is null.");
    if ((node_count && !nodes) || (edge_count && !edges))
        return fail(error, capacity, "Graph arrays cannot be null when counts are non-zero.");
    if (!node_count) return fail(error, capacity, "Road graph must contain at least one node.");

    try {
        std::vector<std::shared_ptr<RoadNode>> indexed;
        indexed.reserve(node_count);
        dsa::HashMap<long long, std::shared_ptr<RoadNode>> next_graph;
        for (size_t i = 0; i < node_count; ++i) {
            const auto& input = nodes[i];
            if (!is_finite_number(input.latitude) || !is_finite_number(input.longitude) ||
                !is_finite_number(input.projected_x) || !is_finite_number(input.projected_y) ||
                input.latitude < -90 || input.latitude > 90 ||
                input.longitude < -180 || input.longitude > 180)
                return fail(error, capacity, "Road graph contains invalid coordinates.");
            auto node = std::make_shared<RoadNode>(input.id, input.latitude, input.longitude);
            node->x = input.projected_x;
            node->y = input.projected_y;
            if (!next_graph.emplace(node->id, node).second)
                return fail(error, capacity, "Road node identifiers must be unique.");
            indexed.push_back(std::move(node));
        }
        for (size_t i = 0; i < edge_count; ++i) {
            const auto& edge = edges[i];
            if (edge.from_index >= node_count || edge.to_index >= node_count ||
                !is_finite_number(edge.distance_km) || !is_finite_number(edge.travel_minutes) ||
                !is_finite_number(edge.estimated_cost) || edge.distance_km < 0 ||
                edge.travel_minutes < 0 || edge.estimated_cost < 0)
                return fail(error, capacity, "Road graph contains an invalid edge.");
            indexed[edge.from_index]->edges.emplace_back(indexed[edge.to_index],
                edge.distance_km, edge.travel_minutes, edge.estimated_cost);
        }

        // Preserve every valid directed component. Kosaraju remains available
        // for diagnostics, but pruning to the largest SCC would discard valid
        // one-way roads and disconnected service areas in real OSM extracts.
        engine->road_nodes.clear();
        for (const auto& node : indexed) engine->road_nodes.emplace(node->id, node);
        engine->optimizer.setRoadNetworkLoaded(!engine->road_nodes.empty());
        engine->optimizer.clearCache();
        return 0;
    } catch (const std::exception& ex) {
        return fail(error, capacity, ex.what());
    } catch (...) {
        return fail(error, capacity, "Failed to load road graph.");
    }
}

int rc_engine_optimize(rc_engine* engine, const rc_node_input* customers,
                       size_t customer_count, const rc_node_input* depots,
                       size_t depot_count, int dedicated, int adhoc,
                       int vehicle_capacity, int use_savings,
                       rc_optimization_output* output, char* error, size_t capacity) {
    if (!output) return fail(error, capacity, "Optimization output cannot be null.");
    reset_output(output);
    if (!engine) return fail(error, capacity, "Native engine is null.");
    if ((customer_count && !customers) || (depot_count && !depots))
        return fail(error, capacity, "Location arrays cannot be null when counts are non-zero.");
    if (customer_count && !depot_count)
        return fail(error, capacity, "At least one depot is required when customers exist.");
    if (customer_count && depot_count != 1)
        return fail(error, capacity, "The native optimizer accepts one depot per call; multi-depot coordination belongs in the service layer.");
    if (customer_count > 100000 || depot_count > 10000)
        return fail(error, capacity, "Optimization input exceeds configured safety limits.");

    try {
        dsa::Array<std::shared_ptr<Node>> customer_nodes, depot_nodes;
        customer_nodes.reserve(customer_count);
        depot_nodes.reserve(depot_count);
        std::unordered_set<int> customer_ids, depot_ids;
        for (size_t i = 0; i < customer_count; ++i) {
            const auto& item = customers[i];
            if (!is_finite_number(item.x) || !is_finite_number(item.y) || item.demand < 0 ||
                item.is_depot != 0 || !customer_ids.insert(item.id).second)
                return fail(error, capacity, "Customer input is invalid or has duplicate IDs.");
            customer_nodes.push_back(make_node(item));
        }
        for (size_t i = 0; i < depot_count; ++i) {
            const auto& item = depots[i];
            if (!is_finite_number(item.x) || !is_finite_number(item.y) || item.demand != 0 ||
                item.is_depot == 0 || !depot_ids.insert(item.id).second)
                return fail(error, capacity, "Depot input is invalid or has duplicate IDs.");
            depot_nodes.push_back(make_node(item));
        }

        const auto routes = engine->optimizer.optimizeElastic(customer_nodes, depot_nodes,
            dedicated, adhoc, vehicle_capacity, use_savings != 0);
        auto* allocated = new rc_route_output[routes.size()]();
        try {
            for (size_t i = 0; i < routes.size(); ++i) {
                const auto& route = routes[i];
                auto& result = allocated[i];
                result.depot_id = route.depot->id;
                result.fleet_tier = route.fleetTier;
                result.stop_count = route.stops.size();
                result.load = route.load();
                result.distance_km = engine->optimizer.routeKm(route.depot, route.stops);
                result.travel_minutes = engine->optimizer.routeMinutes(route.depot, route.stops);
                result.estimated_cost = engine->optimizer.routeCost(route.depot, route.stops);
                result.objective_score = engine->optimizer.routeDistance(route.depot, route.stops);
                if (result.stop_count) {
                    result.stop_ids = new int[result.stop_count];
                    for (size_t j = 0; j < result.stop_count; ++j)
                        result.stop_ids[j] = route.stops[j]->id;
                }

                // Return the actual Dijkstra road geometry for each leg so the
                // browser can draw the computed route rather than a straight chord.
                std::vector<std::shared_ptr<Node>> visit_order;
                visit_order.reserve(route.stops.size() + 2);
                visit_order.push_back(route.depot);
                for (const auto& stop : route.stops) visit_order.push_back(stop);
                visit_order.push_back(route.depot);

                std::vector<double> geometry;
                std::vector<unsigned char> fallback_segments;
                for (size_t leg_index = 0; leg_index + 1 < visit_order.size(); ++leg_index) {
                    const Leg leg = engine->optimizer.leg(
                        visit_order[leg_index], visit_order[leg_index + 1]
                    );
                    if (leg.path.empty()) continue;
                    for (size_t point_index = 0; point_index < leg.path.size(); ++point_index) {
                        const auto& road_node = leg.path[point_index];
                        if (point_index == 0 && !geometry.empty()) {
                            const size_t last = geometry.size() - 2;
                            if (geometry[last] == road_node->lat &&
                                geometry[last + 1] == road_node->lon) continue;
                            geometry.push_back(road_node->lat);
                            geometry.push_back(road_node->lon);
                            fallback_segments.push_back(1);
                            continue;
                        }
                        if (point_index > 0) {
                            fallback_segments.push_back(leg.road_path_found ? 0 : 1);
                        }
                        geometry.push_back(road_node->lat);
                        geometry.push_back(road_node->lon);
                    }
                }
                result.geometry_point_count = geometry.size() / 2;
                if (!geometry.empty()) {
                    result.geometry_lat_lon = new double[geometry.size()];
                    std::copy(geometry.begin(), geometry.end(), result.geometry_lat_lon);
                }
                result.geometry_segment_count = fallback_segments.size();
                if (!fallback_segments.empty()) {
                    result.geometry_segment_fallback = new unsigned char[fallback_segments.size()];
                    std::copy(fallback_segments.begin(), fallback_segments.end(),
                              result.geometry_segment_fallback);
                }
            }
        } catch (...) {
            for (size_t i = 0; i < routes.size(); ++i) {
                delete[] allocated[i].stop_ids;
                delete[] allocated[i].geometry_lat_lon;
                delete[] allocated[i].geometry_segment_fallback;
            }
            delete[] allocated;
            throw;
        }
        output->route_count = routes.size();
        output->routes = allocated;
        return 0;
    } catch (const std::exception& ex) {
        return fail(error, capacity, ex.what());
    } catch (...) {
        return fail(error, capacity, "Native optimization failed.");
    }
}

void rc_optimization_output_free(rc_optimization_output* output) {
    if (!output) return;
    for (size_t i = 0; i < output->route_count; ++i) {
        delete[] output->routes[i].stop_ids;
        delete[] output->routes[i].geometry_lat_lon;
        delete[] output->routes[i].geometry_segment_fallback;
    }
    delete[] output->routes;
    reset_output(output);
}

}
