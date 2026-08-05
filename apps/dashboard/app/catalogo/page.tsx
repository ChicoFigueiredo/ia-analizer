"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Card, Empty, Mono, Scroll, Tag } from "@/components/ui";
import { api, keys } from "@/lib/api";
import type { CatalogModel } from "@/lib/types";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] whitespace-nowrap";

const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });

/** Preço por milhão de tokens é a unidade que dá para comparar de cabeça. */
function perMillion(value: number | null): string {
  return value === null ? "—" : `$${(value * 1e6).toFixed(2)}`;
}

function mediaPrice(model: CatalogModel): string {
  const { min, max } = model.pricing as { min?: number; max?: number };
  if (min === undefined || min === null) return "—";
  return min === max ? `$${min.toFixed(3)}` : `$${min.toFixed(3)}–${(max ?? min).toFixed(3)}`;
}

export default function CatalogPage() {
  const [source, setSource] = useState("openrouter");
  const [search, setSearch] = useState("");

  const catalog = useQuery({
    queryKey: keys.catalog(source, search),
    queryFn: () => api.catalog({ source: source || undefined, search: search || undefined }),
  });
  const sources = useQuery({ queryKey: keys.sources, queryFn: api.sources });
  const prices = useQuery({ queryKey: keys.priceChanges, queryFn: api.priceChanges });

  const isText = source === "openrouter";

  return (
    <div className="grid gap-6">
      <Card
        title="Fontes coletadas"
        subtitle="Cada coleta grava o payload bruto no disco com sha256 — todo número aqui aponta para um arquivo."
      >
        <Scroll>
          <table className="w-full text-sm">
            <thead>
              <tr>
                <th className={TH}>fonte</th>
                <th className={TH}>o que traz</th>
                <th className={TH}>acesso</th>
                <th className={TH}>última coleta</th>
                <th className={TH}>sha256</th>
              </tr>
            </thead>
            <tbody>
              {sources.data?.sources.map((s) => (
                <tr key={s.slug}>
                  <td className={TD}>
                    {s.terms_url ? (
                      <a
                        href={s.terms_url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ color: "var(--series-1)" }}
                      >
                        {s.name}
                      </a>
                    ) : (
                      s.name
                    )}
                  </td>
                  <td className={TD}>{s.brings}</td>
                  <td className={TD}>
                    <Tag>{s.access}</Tag>
                  </td>
                  <td className={`${TD} text-[var(--text-secondary)]`}>
                    {s.last_fetched_at ? s.last_fetched_at.slice(0, 19).replace("T", " ") : "nunca"}
                  </td>
                  <td className={`${TD} font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]`}>
                    {s.last_sha256 ? s.last_sha256.slice(0, 12) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroll>

        {sources.data?.needs_credentials.length ? (
          <p className="mt-4 text-xs text-[var(--text-secondary)]">
            Fontes documentadas que <strong>exigem chave</strong> e por isso não foram
            coletadas:{" "}
            {sources.data.needs_credentials.map((c, i) => (
              <span key={c.slug}>
                {i > 0 ? " · " : ""}
                <Mono>{c.slug}</Mono>
              </span>
            ))}
            . Coletar sem autorização não é uma opção.
          </p>
        ) : null}
      </Card>

      <Card
        title="Catálogo"
        subtitle={
          catalog.data ? (
            <>
              {catalog.data.total} modelos na fotografia mais recente.{" "}
              {isText
                ? "Preço por milhão de tokens."
                : "Preço por geração — não dá para converter para token."}
            </>
          ) : (
            "carregando…"
          )
        }
      >
        <div className="mb-4 flex flex-wrap items-center gap-3 text-sm">
          <label className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)]">fonte</span>
            <select className="field" value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="">todas</option>
              {catalog.data?.sources.map((s) => (
                <option key={s.source} value={s.source}>
                  {s.source} ({s.models})
                </option>
              ))}
            </select>
          </label>
          <input
            className="field min-w-56 flex-1"
            placeholder="filtrar por nome ou slug…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        {catalog.data?.models.length ? (
          <Scroll>
            <div className="max-h-[65vh] overflow-y-auto">
              <table className="tnum w-full text-sm">
                <thead>
                  <tr>
                    <th className={TH}>modelo</th>
                    {!source ? <th className={TH}>fonte</th> : null}
                    <th className={`${TH} text-right`}>contexto</th>
                    <th className={`${TH} text-right`}>
                      {isText ? "entrada $/M" : "preço"}
                    </th>
                    {isText ? <th className={`${TH} text-right`}>saída $/M</th> : null}
                    <th className={TH}>entrada</th>
                    <th className={TH}>saída</th>
                  </tr>
                </thead>
                <tbody>
                  {catalog.data.models.map((model) => (
                    <tr key={`${model.source}:${model.slug}`}>
                      <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                        {model.slug}
                      </td>
                      {!source ? <td className={TD}>{model.source}</td> : null}
                      <td className={`${TD} text-right`}>
                        {model.context_length ? INT.format(model.context_length) : "—"}
                      </td>
                      <td className={`${TD} text-right`}>
                        {isText || model.price_prompt_usd !== null
                          ? perMillion(model.price_prompt_usd)
                          : mediaPrice(model)}
                      </td>
                      {isText ? (
                        <td className={`${TD} text-right`}>
                          {perMillion(model.price_completion_usd)}
                        </td>
                      ) : null}
                      <td className={`${TD} text-xs text-[var(--text-secondary)]`}>
                        {(model.modalities.input ?? []).join(", ") || "—"}
                      </td>
                      <td className={`${TD} text-xs text-[var(--text-secondary)]`}>
                        {(model.modalities.output ?? []).join(", ") || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Scroll>
        ) : (
          <Empty>
            Nada coletado. Rode <Mono>bun run collect all</Mono>.
          </Empty>
        )}
      </Card>

      <Card
        title="Mudanças de preço"
        subtitle="Diff entre as duas fotografias mais recentes. Precisa de pelo menos duas coletas."
      >
        {prices.data?.length ? (
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>modelo</th>
                  <th className={TH}>campo</th>
                  <th className={`${TH} text-right`}>antes</th>
                  <th className={`${TH} text-right`}>depois</th>
                  <th className={`${TH} text-right`}>variação</th>
                </tr>
              </thead>
              <tbody>
                {prices.data.map((change, i) => (
                  <tr key={i}>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {change.model_slug}
                    </td>
                    <td className={TD}>
                      {change.field.replace("price_", "").replace("_usd", "")}
                    </td>
                    <td className={`${TD} text-right`}>{perMillion(change.old_value)}</td>
                    <td className={`${TD} text-right`}>{perMillion(change.new_value)}</td>
                    <td
                      className={`${TD} text-right`}
                      style={{
                        color:
                          change.pct === null
                            ? undefined
                            : change.pct > 0
                              ? "var(--status-critical)"
                              : "var(--status-good)",
                      }}
                    >
                      {change.pct === null ? "—" : `${change.pct > 0 ? "+" : ""}${change.pct.toFixed(1)}%`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        ) : (
          <Empty>
            Nenhuma mudança entre as duas últimas fotografias — ou só existe uma. Rode{" "}
            <Mono>bun run collect openrouter</Mono> de novo mais tarde.
          </Empty>
        )}
      </Card>
    </div>
  );
}
