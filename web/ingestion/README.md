# RouteCraft automatic OSM ingestion

The ingestion package resolves geographic locations to Geofabrik regional PBF
extracts, clips those extracts to the requested planning area, and builds a
directed road graph compatible with the existing RouteCraft C++ optimizer.

## Runtime dependencies

- Python 3.10+
- osmium-tool CLI (for PBF clipping)
- PyOsmium (Python package: osmium)
- Shapely, HTTPX and NumPy

Install Python dependencies with:

    python -m pip install -e web/ingestion

Install the system CLI on Debian/Ubuntu with:

    sudo apt-get update && sudo apt-get install -y osmium-tool

## Data flow

1. Geofabrik's published GeoJSON index is fetched and cached by the worker layer.
2. The resolver selects the smallest leaf extracts intersecting the requested area.
3. PBF files are downloaded from the approved Geofabrik host and SHA-256 hashed.
4. osmium-tool clips each extract to the requested buffered bounding box.
5. PyOsmium streams the clipped data and builds directed road edges.
6. Speed and cost defaults match the existing Java loader: highway defaults,
   maxspeed parsing, a 5–120 km/h clamp, ₹12 per kilometre, and ₹20 toll
   surcharge per segment on a toll-tagged way.
7. The graph is serialized into a versioned NumPy archive plus JSON metadata.

## Important limitations

This is the ingestion core, not yet a deployed worker. Job queueing, durable
artifact storage, graph-registry persistence, provider refresh policy and
worker resource limits are wired in the backend milestone. The first graph
builder preserves the current desktop road-class/access model and does not
claim live traffic, turn restrictions, conditional access or vehicle profiles.
