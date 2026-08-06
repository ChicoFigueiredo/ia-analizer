"use client";

import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { createContext, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { ApiError, api, keys } from "@/lib/api";
import { useParam, writeParam } from "@/lib/url-state";

type Filters = {
  /** Execucao selecionada; cai na mais recente quando a URL nao diz nada. */
  runId: number | null;
  profile: string;
  logScale: boolean;
  /** Estado da consulta de execucoes, para as telas nao confundirem "sem
   *  dado" com "API fora do ar". */
  runsStatus: "pending" | "error" | "success";
  apiOffline: boolean;
  setRunId: (id: number) => void;
  setProfile: (slug: string) => void;
  setLogScale: (on: boolean) => void;
};

const FiltersContext = createContext<Filters | null>(null);

export function useFilters(): Filters {
  const ctx = useContext(FiltersContext);
  if (!ctx) throw new Error("useFilters precisa estar dentro de <Providers>");
  return ctx;
}

function FiltersProvider({ children }: { children: ReactNode }) {
  const runParam = useParam("run");
  const profile = useParam("perfil");
  const logScale = useParam("log") === "1";
  const runs = useQuery({ queryKey: keys.runs, queryFn: api.runs });

  // Derivado, nunca sincronizado por efeito: sem run na URL, usa a mais recente.
  const runId = runParam ? Number(runParam) : (runs.data?.[0]?.id ?? null);

  const apiOffline = runs.isError && (runs.error as ApiError)?.offline !== false;

  const value = useMemo<Filters>(
    () => ({
      runId,
      profile,
      logScale,
      runsStatus: runs.status,
      apiOffline,
      setRunId: (id) => writeParam("run", String(id)),
      setProfile: (slug) => writeParam("perfil", slug),
      setLogScale: (on) => writeParam("log", on ? "1" : ""),
    }),
    [runId, profile, logScale, runs.status, apiOffline],
  );

  return <FiltersContext.Provider value={value}>{children}</FiltersContext.Provider>;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            refetchOnWindowFocus: false,
            // A API e local: os tres retries com backoff do padrao so atrasam
            // a ma noticia. Um retry curto basta para nao acusar queda por um
            // soluco de conexao, e ainda avisa em menos de um segundo.
            retry: 1,
            retryDelay: 400,
            // Segura o render anterior durante o refetch em vez de piscar
            // esqueleto e pular o layout.
            placeholderData: <T,>(previous: T) => previous,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={client}>
      <FiltersProvider>{children}</FiltersProvider>
    </QueryClientProvider>
  );
}
