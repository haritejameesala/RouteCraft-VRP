#!/usr/bin/env bash
set -Eeuo pipefail
cd /app/web/backend
if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "ERROR: DATABASE_URL is required for database-backed RouteCraft endpoints." >&2
fi
worker_loop() {
  while true; do
    echo "[routecraft] starting queue worker"
    python -m app.worker || echo "[routecraft] worker exited; restarting after 5s" >&2
    sleep 5
  done
}
worker_loop &
WORKER_PID=$!
shutdown() {
  echo "[routecraft] shutting down"
  kill "$WORKER_PID" 2>/dev/null || true
  wait "$WORKER_PID" 2>/dev/null || true
}
trap shutdown EXIT INT TERM
uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --proxy-headers
