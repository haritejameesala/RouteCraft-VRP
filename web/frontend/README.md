# RouteCraft web frontend

Next.js map workspace for the RouteCraft multi-depot vehicle-routing engine.

## Local development

    cp .env.example .env.local
    npm install
    npm run dev

The API must be running at the URL configured by NEXT_PUBLIC_API_BASE_URL.

## Map tiles

The default OpenStreetMap standard tile URL is intended for local development
and light testing only. Before a public production launch, configure a tile
provider or self-hosted tile service that permits your expected traffic. Keep
OpenStreetMap attribution visible.

## Main interaction

- Choose Add depot or Add customer, then click the map.
- Configure each depot's dedicated and ad-hoc fleet counts.
- Set vehicle capacity, construction algorithm and objective weights.
- Optimize; the frontend automatically ensures a road graph exists before
  submitting the optimization job.
- Completed road paths are rendered from the C++ Dijkstra geometry returned by
  the native adapter.
