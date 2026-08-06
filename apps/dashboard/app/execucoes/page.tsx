"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { AttemptDetailPanel } from "@/components/AttemptDetail";
import { Card, Empty, Mono, Scroll } from "@/components/ui";
import { api, keys } from "@/lib/api";
import { money, seconds } from "@/lib/format";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] whitespace-nowrap";

export default function AttemptsPage() {
  const { runId, apiOffline } = useFilters();
  const [selected, setSelected] = useState<number | null>(null);

  const attempts = useQuery({
    queryKey: keys.attempts(runId ?? 0),
    queryFn: () => api.attempts(runId as number),
    enabled: runId !== null,
  });

  if (runId === null) {
    if (apiOffline) return null;
    return (
      <Card>
        <Empty>Nenhuma execução selecionada.</Empty>
      </Card>
    );
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card
        title="Execuções"
        subtitle="Clique numa linha para ver a resposta, as notas e a procedência."
      >
        {attempts.data?.length ? (
          <Scroll>
            <div className="max-h-[70vh] overflow-y-auto">
              <table className="tnum w-full text-sm">
                <thead>
                  <tr>
                    <th className={TH}>#</th>
                    <th className={TH}>alvo</th>
                    <th className={TH}>caso</th>
                    <th className={`${TH} text-right`}>rep</th>
                    <th className={`${TH} text-right`}>custo</th>
                    <th className={`${TH} text-right`}>latência</th>
                    <th className={TH}>servido por</th>
                  </tr>
                </thead>
                <tbody>
                  {attempts.data.map((attempt) => (
                    <tr
                      key={attempt.id}
                      onClick={() => setSelected(attempt.id)}
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelected(attempt.id);
                        }
                      }}
                      className="cursor-pointer"
                      style={{
                        background:
                          selected === attempt.id
                            ? "color-mix(in srgb, var(--series-1) 9%, transparent)"
                            : undefined,
                      }}
                    >
                      <td className={TD}>{attempt.id}</td>
                      <td className={TD}>{attempt.target}</td>
                      <td className={TD}>
                        {attempt.case}
                        {attempt.status !== "ok" ? (
                          <span
                            className="ml-2 text-xs"
                            style={{ color: "var(--status-critical)" }}
                          >
                            ⚠ {attempt.error_type ?? attempt.status}
                          </span>
                        ) : null}
                      </td>
                      <td className={`${TD} text-right`}>{attempt.repeat}</td>
                      <td className={`${TD} text-right`}>{money(attempt.cost_usd)}</td>
                      <td className={`${TD} text-right`}>{seconds(attempt.latency_ms)}</td>
                      <td className={`${TD} text-xs text-[var(--text-muted)]`}>
                        {attempt.provider ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Scroll>
        ) : (
          <Empty>
            Nada executado nesta run ainda. Rode <Mono>bun run bench:run {runId}</Mono>.
          </Empty>
        )}
      </Card>

      {selected === null ? (
        <Card title="Detalhe">
          <Empty>Nenhuma execução selecionada.</Empty>
        </Card>
      ) : (
        <AttemptDetailPanel attemptId={selected} />
      )}
    </div>
  );
}
