"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { DimensionsTable, LeaderboardTable } from "@/components/LeaderboardTables";
import { ScatterQualityCost } from "@/components/ScatterQualityCost";
import { HeatLegend, Heatmap } from "@/components/Heatmap";
import { Card, Empty, LogToggle, Mono, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";

export default function LeaderboardPage() {
  const { runId, profile, runsStatus, apiOffline } = useFilters();
  const [logScale, setLogScale] = useState(false);
  const [metricaMapa, setMetricaMapa] = useState<string | undefined>(undefined);

  const board = useQuery({
    queryKey: keys.leaderboard(runId ?? 0, profile),
    queryFn: () => api.leaderboard(runId as number, profile || undefined),
    enabled: runId !== null,
  });

  const matrix = useQuery({
    queryKey: keys.matrix(runId ?? 0, metricaMapa ?? ""),
    queryFn: () => api.matrix(runId as number, metricaMapa),
    enabled: runId !== null,
  });

  if (runId === null) {
    // Com a API fora do ar o banner do topo ja explica; repetir aqui uma
    // mensagem de "sem dado" mandaria o usuario rodar um benchmark quando o
    // que falta e subir a API.
    if (apiOffline) return null;
    if (runsStatus === "pending") {
      return (
        <Card>
          <Empty>Carregando…</Empty>
        </Card>
      );
    }
    return (
      <Card>
        <Empty>
          Nenhuma execução ainda. Rode <Mono>bun run bench:plan</Mono> e{" "}
          <Mono>bun run bench:run</Mono>.
        </Empty>
      </Card>
    );
  }
  if (board.isError) {
    return (
      <Card>
        <Empty>Falha ao carregar: {(board.error as Error).message}</Empty>
      </Card>
    );
  }
  if (!board.data) {
    return (
      <Card>
        <Empty>Carregando…</Empty>
      </Card>
    );
  }

  const data = board.data;

  return (
    <div className="grid gap-6" style={{ opacity: board.isFetching ? 0.6 : 1 }}>
      {data.warnings.length > 0 ? (
        <div className="grid gap-2">
          {data.warnings.map((warning, i) => (
            <Warning key={i}>{warning}</Warning>
          ))}
        </div>
      ) : null}

      <Card
        title="Qualidade × custo"
        controls={<LogToggle value={logScale} onChange={setLogScale} />}
        subtitle={
          <>
            Custo cresce para a direita e qualidade para cima, então a melhor região é o
            canto <strong>superior esquerdo</strong>. Cada ponto é uma configuração de
            execução — não um modelo.
          </>
        }
      >
        <ScatterQualityCost
          entries={data.entries}
          logScale={logScale}
          hasProfile={Boolean(data.profile)}
        />
      </Card>

      <Card
        title="Ranking"
        subtitle={
          data.profile ? (
            <>
              Ordenado pelo perfil <strong>{data.profile} v{data.profile_version}</strong>.
              Cobertura abaixo de 100% significa que alguma métrica do perfil ainda não tem
              dado — ela não vira zero, sai da conta.
            </>
          ) : (
            <>Sem perfil de pesos: nenhuma ordenação por qualidade foi aplicada.</>
          )
        }
      >
        <LeaderboardTable board={data} />
      </Card>

      <Card
        title="Dimensões"
        subtitle={
          <>
            O total nunca vale sozinho. <Mono>±</Mono> é o desvio entre repetições do mesmo
            caso — número alto significa resposta instável, não modelo ruim.
          </>
        }
      >
        <DimensionsTable board={data} />
      </Card>

      {matrix.data?.metric ? (
        <Card
          title="Mapa: métrica × caso"
          controls={
            <label className="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
              métrica
              <select
                className="field"
                value={matrix.data.metric}
                onChange={(e) => setMetricaMapa(e.target.value)}
              >
                {matrix.data.metrics_available.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
          }
          subtitle="Média por caso, entre as repetições. É aqui que aparece qual caso derruba qual alvo — o ranking sozinho esconde isso."
        >
          <Heatmap
            rows={matrix.data.targets}
            cols={matrix.data.cases}
            cells={matrix.data.cells.map((c) => ({
              row: c.target,
              col: c.case,
              value: c.value,
              n: c.n,
            }))}
            min={matrix.data.scale_min ?? Math.min(...matrix.data.cells.map((c) => c.value), 0)}
            max={matrix.data.scale_max ?? Math.max(...matrix.data.cells.map((c) => c.value), 1)}
            higherIsBetter={matrix.data.higher_is_better}
            format={(v) => v.toFixed(2)}
            empty="Nenhuma medição para esta métrica."
          />
          <HeatLegend
            min={matrix.data.scale_min ?? Math.min(...matrix.data.cells.map((c) => c.value), 0)}
            max={matrix.data.scale_max ?? Math.max(...matrix.data.cells.map((c) => c.value), 1)}
            higherIsBetter={matrix.data.higher_is_better}
          />
        </Card>
      ) : null}

      <Card title="Procedência">
        <p className="text-xs text-[var(--text-secondary)]">
          Suite <strong>{data.suite} v{data.suite_version}</strong> · batches de medição
          usados:{" "}
          <Mono>
            {Object.entries(data.batches_used)
              .map(([kind, id]) => `${kind}=${id}`)
              .join(" · ") || "nenhum"}
          </Mono>
        </p>
      </Card>
    </div>
  );
}
