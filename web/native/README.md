# RouteCraft Native Engine

This directory exposes the existing RouteCraft C++17 optimizer through a stable
C ABI. It reuses the existing DSA source files and does not reimplement Dijkstra,
route construction, fleet allocation, or 2-opt.

## Build

From the repository root:

    cmake -S web/native -B build/native -DCMAKE_BUILD_TYPE=Release
    cmake --build build/native --config Release

The output library is named routecraft (routecraft.dll, libroutecraft.so, or
libroutecraft.dylib, depending on the platform).

## ABI ownership

- rc_engine_create creates one isolated optimizer and road graph.
- rc_engine_load_graph copies graph data into that engine.
- rc_engine_optimize returns an allocated result.
- rc_optimization_output_free releases every nested result allocation.
- rc_engine_destroy releases the engine and its graph.

Every successful optimization result must be freed exactly once. Never pass C++
objects or exceptions across this ABI.

## Coordinate contract

rc_node_input.x and .y are projected coordinates in the same coordinate system
as road graph projected_x and projected_y. They are not raw longitude and
latitude. Geographic projection and nearest-road snapping belong in the
ingestion / graph-loading layer.

## Compatibility note

The first ABI version intentionally retains the desktop application's current
largest-strongly-connected-component filtering so migration parity can be
measured. This behavior needs a separate correctness review before production
road-network coverage is considered complete.
