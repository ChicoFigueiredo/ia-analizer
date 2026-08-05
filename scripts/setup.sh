#!/usr/bin/env bash
# Prepara tudo: venv Python, dependencias do painel, banco e diretorios.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

command -v uv >/dev/null || { echo "erro: uv nao instalado (https://docs.astral.sh/uv/)" >&2; exit 1; }
command -v bun >/dev/null || { echo "erro: bun nao instalado (https://bun.sh)" >&2; exit 1; }

echo "==> ambiente Python"
uv venv --python 3.12
uv pip install -e ".[dev]"

echo "==> painel (Next.js)"
(cd apps/dashboard && bun install)

echo "==> banco e migrations"
"$ROOT/.venv/bin/obsv" init

if [ ! -f .env ]; then
  cp .env.example .env
  echo
  echo "criei o .env a partir do exemplo. Preencha as DUAS chaves:"
  echo "  OPENROUTER_API_KEY   - executa os modelos candidatos"
  echo "  OBSV_AGENT_API_KEY   - chave dedicada do juiz (precisa ser diferente)"
fi

echo
echo "pronto. Proximos passos:"
echo "  bun run collect:all    # coleta OpenRouter, DeepSWE e ImageRouter"
echo "  bun run demo           # roda a suite de exemplo ponta a ponta"
echo "  bun run dev            # API + painel juntos"
