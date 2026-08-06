"use client";

import { useQuery } from "@tanstack/react-query";

import { useFilters } from "@/app/providers";
import { DimensionsTable, LeaderboardTable } from "@/components/LeaderboardTables";
import { ScatterQualityCost } from "@/components/ScatterQualityCost";
import { Card, Empty, Mono, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";

export default function LeaderboardPage() {
  const { runId, profile, logScale, runsStatus, apiOffline } = useFilters();

  const board = useQuery({
    queryKey: keys.leaderboard(runId ?? 0, profile),
    queryFn: () => api.leaderboard(runId as number, profile || undefined),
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
