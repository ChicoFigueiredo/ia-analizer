#!/usr/bin/env bash
# Repassa argumentos para a CLI Python dentro do venv do projeto.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/.venv/bin/obsv"

if [ ! -x "$BIN" ]; then
  echo "erro: ambiente Python nao encontrado em .venv" >&2
  echo "      rode primeiro: bun run setup" >&2
  exit 1
fi

cd "$ROOT"
exec "$BIN" "$@"
