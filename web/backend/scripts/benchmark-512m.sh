#!/usr/bin/env bash
set -euo pipefail
: "${GRAPH_FILE:?Set GRAPH_FILE to the Trichy graph .npz path}"
: "${PAYLOAD_FILE:?Set PAYLOAD_FILE to a representative optimization payload JSON}"
IMAGE="${IMAGE:-routecraft-backend:benchmark}"
docker build -f web/backend/Dockerfile -t "$IMAGE" .
docker run --rm --memory=512m --memory-swap=512m --cpus=0.1 \
  -v "$(realpath "$GRAPH_FILE"):/bench/graph.npz:ro" \
  -v "$(realpath "$PAYLOAD_FILE"):/bench/payload.json:ro" \
  --entrypoint /bin/sh "$IMAGE" -lc '
    /usr/bin/time -v python -m app.solver_process --graph /bench/graph.npz --payload /bench/payload.json --output /tmp/result.json
    if [ -r /sys/fs/cgroup/memory.peak ]; then echo "cgroup_peak_bytes=$(cat /sys/fs/cgroup/memory.peak)"; fi
  '
