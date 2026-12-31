#!/usr/bin/env bash
set -Eeuo pipefail
case "${1:-api}" in
  api) exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" ;;
  worker) exec python -m app.worker ;;
  combined)
    python -m app.worker &
    worker_pid=$!
    uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" &
    api_pid=$!
    shutdown() {
      kill "$api_pid" "$worker_pid" 2>/dev/null || true
      wait "$api_pid" "$worker_pid" 2>/dev/null || true
    }
    trap shutdown INT TERM EXIT
    set +e
    wait -n "$api_pid" "$worker_pid"
    status=$?
    set -e
    shutdown
    exit "$status"
    ;;
  *) echo "Usage: routecraft-entrypoint {api|worker|combined}" >&2; exit 2 ;;
esac
