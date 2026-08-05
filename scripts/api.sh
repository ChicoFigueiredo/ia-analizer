#!/usr/bin/env bash
# API de leitura (FastAPI). O painel Next.js consome ela via rewrite.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PORT="${OBSV_API_PORT:-8787}"
HOST="${OBSV_API_HOST:-127.0.0.1}"

if [ ! -x ".venv/bin/uvicorn" ]; then
  echo "erro: ambiente Python nao encontrado. Rode: bun run setup" >&2
  exit 1
fi

exec .venv/bin/uvicorn obsv.api.app:api --host "$HOST" --port "$PORT" "$@"
