"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname } from "next/navigation";

import { useFilters } from "@/app/providers";
import { api, keys } from "@/lib/api";

// A barra escolhe execucao e perfil de pesos. Nas telas de catalogo, fontes e
// fotografia ela nao muda nada - e um controle que nao faz nada e pior do que
// controle nenhum: sugere que a tela depende dele.
const TELAS_COM_EXECUCAO = ["/meus-benchmarks", "/execucoes", "/revisao"];

export function FilterBar() {
  const pathname = usePathname();
  const { runId, profile, apiOffline, setRunId, setProfile } = useFilters();

  const runs = useQuery({ queryKey: keys.runs, queryFn: api.runs });
  const profiles = useQuery({ queryKey: keys.profiles, queryFn: api.profiles });
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });

  if (!TELAS_COM_EXECUCAO.some((rota) => pathname.startsWith(rota))) {
    return (
      <div className="ml-auto flex flex-wrap items-center gap-3 text-sm">
        {health.data ? (
          <span className="font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]">
            juiz: {health.data.judge_model}
            {health.data.agent_key_configured ? "" : " · sem chave dedicada"}
          </span>
        ) : null}
      </div>
    );
  }

  return (
    <div className="ml-auto flex flex-wrap items-center gap-3 text-sm">
      <label className="flex items-center gap-2">
        <span className="text-[var(--text-secondary)]">execução</span>
        <select
          className="field"
          value={runId ?? ""}
          onChange={(e) => setRunId(Number(e.target.value))}
          disabled={!runs.data?.length}
        >
          {runs.data?.length ? (
            runs.data.map((run) => (
              <option key={run.id} value={run.id}>
                #{run.id} · {run.suite} v{run.suite_version} · {run.attempts_ok}/
                {run.attempts_total} ok · ${run.cost_usd.toFixed(4)}
              </option>
            ))
          ) : (
            // Com a API fora do ar nao se sabe se ha execucao: dizer "nenhuma"
            // seria afirmar o que nao foi possivel consultar.
            <option value="">{apiOffline ? "—" : "nenhuma execução ainda"}</option>
          )}
        </select>
      </label>

      <label className="flex items-center gap-2">
        <span className="text-[var(--text-secondary)]">perfil de pesos</span>
        <select
          className="field"
          value={profile}
          onChange={(e) => setProfile(e.target.value)}
        >
          <option value="">— nenhum (sem ranking) —</option>
          {profiles.data?.map((p) => (
            <option key={p.slug} value={p.slug}>
              {p.name} v{p.version}
            </option>
          ))}
        </select>
      </label>

      {health.data ? (
        <span className="font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]">
          juiz: {health.data.judge_model}
          {health.data.agent_key_configured ? "" : " · sem chave dedicada"}
        </span>
      ) : null}
    </div>
  );
}
