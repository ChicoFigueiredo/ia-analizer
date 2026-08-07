"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Scroll, Tag } from "@/components/ui";
import { api, keys } from "@/lib/api";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";
const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });

const perMilhao = (v: number | null) => (v === null ? "—" : `$${(v * 1e6).toFixed(2)}`);

export default function ModelosPage() {
  const { apiOffline } = useFilters();
  const [busca, setBusca] = useState("");

  const modelos = useQuery({
    queryKey: keys.models(busca),
    queryFn: () => api.models(busca || undefined),
  });

  if (apiOffline) return null;

  const linhas = modelos.data?.models ?? [];
  const pendentes = modelos.data?.fila?.pendente ?? 0;

  return (
    <div className="grid gap-6">
      <Card
        title="Modelos canônicos"
        subtitle={
          <>
            Um modelo por linha, independentemente de como cada fonte o chama. A busca cobre o
            nome de <strong>qualquer</strong> fonte — procure por <Mono>claude-opus-5</Mono> ou
            por <Mono>anthropic/claude-opus-5</Mono> e você chega no mesmo lugar.
          </>
        }
      >
        <div className="flex flex-wrap items-center gap-3">
          <input
            className="field min-w-64 flex-1"
            placeholder="buscar por nome de qualquer fonte…"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
          />
          <span className="tnum text-xs text-[var(--text-muted)]">
            {linhas.length} modelos
          </span>
          {pendentes > 0 ? (
            <Link href="/identidade" className="text-xs underline">
              {pendentes} aliases esperando decisão
            </Link>
          ) : null}
        </div>
      </Card>

      <Card>
        {linhas.length === 0 ? (
          <Empty>
            Nenhum modelo canônico ainda. Rode <Mono>bun run collect all</Mono> e depois{" "}
            <Mono>bun run identity:backfill</Mono>.
          </Empty>
        ) : (
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>modelo</th>
                  <th className={TH}>chave canônica</th>
                  <th className={`${TH} text-right`}>contexto</th>
                  <th className={`${TH} text-right`}>entrada $/M</th>
                  <th className={`${TH} text-right`}>saída $/M</th>
                  <th className={`${TH} text-right`}>aliases</th>
                  <th className={TH}>fontes</th>
                </tr>
              </thead>
              <tbody>
                {linhas.map((m) => (
                  <tr key={m.id}>
                    <td className={TD}>
                      <Link href={`/modelo/${m.id}`} className="underline">
                        {m.display_name}
                      </Link>
                    </td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {m.canonical_key}
                    </td>
                    <td className={`${TD} text-right`}>
                      {m.context_length ? INT.format(m.context_length) : "—"}
                    </td>
                    <td className={`${TD} text-right`}>{perMilhao(m.price_prompt_usd)}</td>
                    <td className={`${TD} text-right`}>{perMilhao(m.price_completion_usd)}</td>
                    <td className={`${TD} text-right`}>{m.aliases}</td>
                    <td className={TD}>
                      <span className="flex flex-wrap gap-1">
                        {m.fontes.map((f) => (
                          <Tag key={f}>{f}</Tag>
                        ))}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        )}
      </Card>
    </div>
  );
}
