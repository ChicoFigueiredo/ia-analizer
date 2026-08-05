#!/usr/bin/env bash
# Ciclo completo com a suite de exemplo. Gasta dinheiro de verdade (~US$ 0,04).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

OBSV="bash scripts/obsv.sh"
SUITE="benchmarks/exemplo-ptbr"
PROFILE="benchmarks/profiles/conversa-aluno.yaml"
BUDGET="${OBSV_DEMO_BUDGET:-0.25}"

echo "==> validando a suite (nao gasta nada)"
$OBSV suite validate "$SUITE"

echo
echo "==> compilando a matriz"
$OBSV plan "$SUITE" -t "$SUITE/targets.yaml" --notes "bun run demo"

RUN_ID="$($OBSV runs --limit 1 2>/dev/null | grep -oE '^│ +[0-9]+' | grep -oE '[0-9]+' | head -1)"
if [ -z "$RUN_ID" ]; then
  echo "erro: nao consegui descobrir o id da run. Rode 'bun run bench:runs' e siga manualmente." >&2
  exit 1
fi

echo
read -r -p "executar a run $RUN_ID com teto de US\$ $BUDGET? [s/N] " ok
case "$ok" in
  s|S|y|Y) ;;
  *) echo "abortado. Para executar depois: bun run bench:run $RUN_ID"; exit 0 ;;
esac

$OBSV run "$RUN_ID" --budget "$BUDGET"
$OBSV measure "$RUN_ID"
$OBSV score "$RUN_ID" -p "$PROFILE"
$OBSV export "$RUN_ID" --format md -p "$PROFILE"

echo
echo "pronto. Veja no painel:  bun run dev"
