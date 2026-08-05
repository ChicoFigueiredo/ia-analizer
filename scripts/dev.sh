#!/usr/bin/env bash
# Sobe API + painel juntos e derruba os dois com Ctrl+C.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

API_PORT="${OBSV_API_PORT:-8787}"
PANEL_PORT="${OBSV_PANEL_PORT:-3000}"

if [ ! -d apps/dashboard/node_modules ]; then
  echo "==> instalando dependencias do painel"
  (cd apps/dashboard && bun install)
fi

cleanup() {
  trap - INT TERM EXIT
  [ -n "${API_PID:-}" ] && kill "$API_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "==> API      http://127.0.0.1:$API_PORT"
OBSV_API_PORT="$API_PORT" bash scripts/api.sh &
API_PID=$!

sleep 2
echo "==> painel   http://127.0.0.1:$PANEL_PORT"
cd apps/dashboard
OBSV_API_URL="http://127.0.0.1:$API_PORT" bun run dev --port "$PANEL_PORT"
