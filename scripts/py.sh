#!/usr/bin/env bash
# Roda qualquer executavel do venv (pytest, ruff, alembic...).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOL="${1:-}"; shift || true

if [ -z "$TOOL" ]; then
  echo "uso: scripts/py.sh <ferramenta> [args...]" >&2
  exit 2
fi
if [ ! -x "$ROOT/.venv/bin/$TOOL" ]; then
  echo "erro: $TOOL nao encontrado no .venv. Rode: bun run setup" >&2
  exit 1
fi

cd "$ROOT"
exec "$ROOT/.venv/bin/$TOOL" "$@"
