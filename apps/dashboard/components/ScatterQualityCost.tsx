"use client";

import { money, moneyAuto, num, percent, shortHash } from "@/lib/format";
import type { LeaderboardEntry } from "@/lib/types";
import { ScatterPlot, type ScatterPoint } from "./ScatterPlot";
import { Empty } from "./ui";

export function ScatterQualityCost({
  entries,
  logScale,
  hasProfile,
}: {
  entries: LeaderboardEntry[];
  logScale: boolean;
  hasProfile: boolean;
}) {
  if (!hasProfile) {
    return (
      <Empty>
        Escolha um perfil de pesos para posicionar os alvos no eixo de qualidade. Sem
        perfil não existe score composto — e ordenar sem pesos declarados seria inventar
        um ranking.
      </Empty>
    );
  }

  const points: ScatterPoint[] = entries
    .filter((e) => e.composite !== null && e.cost_usd_mean !== null && e.cost_usd_mean > 0)
    .map((e) => ({
      key: e.config_hash,
      label: e.label,
      // Configurações do mesmo modelo ligadas por linha: é assim que se lê
      // "esforço de raciocínio alto compensa o custo?".
      group: e.model_slug,
      x: e.cost_usd_mean as number,
      y: e.composite as number,
      highlight: e.pareto,
      sub: e.model_slug,
      detail: [
        { label: "score", value: num(e.composite) },
        { label: "custo médio", value: money(e.cost_usd_mean) },
        { label: "cobertura", value: percent(e.coverage) },
        { label: "config", value: shortHash(e.config_hash) },
      ],
    }));

  return (
    <ScatterPlot
      points={points}
      logScale={logScale}
      yDomain={[0, 1]}
      formatX={moneyAuto}
      formatY={(v) => v.toFixed(2)}
      xAxisLabel="custo médio por resposta →"
      yAxisLabel="↑ melhor qualidade"
      mutedLabel="dominado (existe alternativa igual ou melhor por menos)"
      empty="Nenhum alvo tem score e custo medidos ainda."
    />
  );
}
