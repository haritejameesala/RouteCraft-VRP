#ifndef ROUTECRAFT_C_H
#define ROUTECRAFT_C_H

#include <stddef.h>

#if defined(_WIN32)
#  if defined(ROUTECRAFT_BUILD)
#    define RC_API __declspec(dllexport)
#  else
#    define RC_API __declspec(dllimport)
#  endif
#else
#  define RC_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct rc_engine rc_engine;

typedef struct rc_node_input {
    int id;
    double x;
    double y;
    int demand;
    int is_depot;
    const char* name;
} rc_node_input;

typedef struct rc_road_node_input {
    long long id;
    double latitude;
    double longitude;
    double projected_x;
    double projected_y;
} rc_road_node_input;

typedef struct rc_road_edge_input {
    size_t from_index;
    size_t to_index;
    double distance_km;
    double travel_minutes;
    double estimated_cost;
} rc_road_edge_input;

typedef struct rc_route_output {
    int depot_id;
    int fleet_tier;
    size_t stop_count;
    int* stop_ids;
    size_t geometry_point_count;
    double* geometry_lat_lon;
    size_t geometry_segment_count;
    unsigned char* geometry_segment_fallback;
    int load;
    double distance_km;
    double travel_minutes;
    double estimated_cost;
    double objective_score;
} rc_route_output;

typedef struct rc_optimization_output {
    size_t route_count;
    rc_route_output* routes;
} rc_optimization_output;

RC_API rc_engine* rc_engine_create(char* error, size_t error_capacity);
RC_API void rc_engine_destroy(rc_engine* engine);
RC_API int rc_engine_set_weights(rc_engine*, double, double, double, char*, size_t);
RC_API int rc_engine_load_graph(rc_engine*, const rc_road_node_input*, size_t,
                                const rc_road_edge_input*, size_t, char*, size_t);
RC_API int rc_engine_optimize(rc_engine*, const rc_node_input*, size_t,
                              const rc_node_input*, size_t, int, int, int, int,
                              rc_optimization_output*, char*, size_t);
RC_API void rc_optimization_output_free(rc_optimization_output* output);

#ifdef __cplusplus
}
#endif
#endif
