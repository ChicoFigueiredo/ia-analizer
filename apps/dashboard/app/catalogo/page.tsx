"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { ScatterPlot, type ScatterPoint } from "@/components/ScatterPlot";
import { Card, Empty, LogToggle, Mono, Scroll, Tag, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";
import { moneyAuto } from "@/lib/format";
import type { CatalogModel } from "@/lib/types";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] whitespace-nowrap";

const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });

const perMillion = (v: number | null) => (v === null ? "—" : `$${(v * 1e6).toFixed(2)}`);

function mediaPrice(model: CatalogModel): string {
  const { min, max } = model.pricing as { min?: number; max?: number };
  if (min === undefined || min === null) return "—";
  return min === max ? `$${min.toFixed(3)}` : `$${min.toFixed(3)}–${(max ?? min).toFixed(3)}`;
}

export default function CatalogPage() {
  const { apiOffline } = useFilters();
  const queryClient = useQueryClient();
  const [source, setSource] = useState("openrouter");
  const [search, setSearch] = useState("");
  const [apenasIncluidos, setApenasIncluidos] = useState(false);
  const [logScale, setLogScale] = useState(true);

  const catalog = useQuery({
    queryKey: keys.catalog(source, search, apenasIncluidos),
    queryFn: () =>
      api.catalog({
        source: source || undefined,
        search: search || undefined,
        incluidos: apenasIncluidos,
      }),
  });
  const sources = useQuery({ queryKey: keys.sources, queryFn: api.sources });
  const prices = useQuery({ queryKey: keys.priceChanges, queryFn: api.priceChanges });

  const pin = useMutation({
    mutationFn: api.pin,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["catalog"] }),
  });

  if (apiOffline) return null;

  const isText = source === "openrouter";
  const policy = catalog.data?.policy;
  const modelos = catalog.data?.models ?? [];

  // Preço × contexto: só modelos de texto com os dois valores. Uma cor de
  // série, com os incluídos em destaque e os excluídos recessivos.
  const pontos: ScatterPoint[] = modelos
    .filter((m) => m.price_prompt_usd !== null && m.context_length)
    .map((m) => ({
      key: `${m.source}:${m.slug}`,
      label: m.slug.split("/").pop() ?? m.slug,
      x: (m.price_prompt_usd as number) * 1e6,
      y: m.context_length as number,
      highlight: m.incluido,
      sub: m.slug,
      detail: [
        { label: "entrada $/M", value: perMillion(m.price_prompt_usd) },
        { label: "saída $/M", value: perMillion(m.price_completion_usd) },
        { label: "contexto", value: m.context_length ? INT.format(m.context_length) : "—" },
        { label: "no catálogo", value: m.incluido ? "sim" : "não" },
      ],
    }));

  const maxContexto = Math.max(...pontos.map((p) => p.y), 1);

  return (
    <div className="grid gap-6">
      <Card
        title="Política de catálogo"
        subtitle={
          <>
            Decide o que aparece nas telas e no comparador. Nada é apagado — a coleta
            continua guardando tudo, e cada modelo carrega o motivo da decisão.
          </>
        }
      >
        {policy?.erro ? (
          <Warning>
            <Mono>{policy.caminho}</Mono> não pôde ser lido: {policy.erro}
          </Warning>
        ) : null}

        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
          <span>
            <strong className="tnum">{catalog.data?.incluidos ?? 0}</strong> de{" "}
            <span className="tnum">{catalog.data?.total ?? 0}</span> modelos entram
          </span>
          {policy?.existe ? (
            <>
              <span className="text-[var(--text-secondary)]">
                <Mono>{policy.caminho}</Mono> v{policy.version} · {policy.regras_incluir}{" "}
                regra(s) de incluir · {policy.regras_excluir} de excluir ·{" "}
                {policy.monitorados.length} monitorado(s)
              </span>
              {policy.sha256 ? <Mono>sha {policy.sha256.slice(0, 12)}</Mono> : null}
            </>
          ) : (
            <span className="text-[var(--text-secondary)]">
              Sem <Mono>{policy?.caminho ?? "catalog-policy.yaml"}</Mono> — tudo entra por
              padrão.
            </span>
          )}
        </div>
        {policy?.descricao ? (
          <p className="mt-2 text-xs text-[var(--text-secondary)]">{policy.descricao}</p>
        ) : null}
        <p className="mt-2 text-xs text-[var(--text-muted)]">
          Regras ficam no arquivo, versionadas em git. A estrela e o olho na tabela abaixo
          resolvem o caso a caso e sempre aparecem como “marcação”, nunca como critério.
        </p>
      </Card>

      <Card
        title="Preço × contexto"
        subtitle="Quem entrega janela grande por pouco fica no alto à esquerda. Só modelos com preço por token."
        controls={<LogToggle value={logScale} onChange={setLogScale} label="escala log no preço" />}
      >
        <ScatterPlot
          points={pontos}
          logScale={logScale}
          yDomain={[0, maxContexto]}
          formatX={moneyAuto}
          formatY={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(Math.round(v)))}
          xAxisLabel="preço de entrada por milhão de tokens →"
          yAxisLabel="↑ janela de contexto"
          highlightLabel="entra no catálogo"
          mutedLabel="fora pela política"
          groupLabel=""
          empty="Nenhum modelo com preço por token e contexto nesta seleção."
        />
      </Card>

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
          isText ? "Preço por milhão de tokens." : "Preço por geração — não converte para token."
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
          <label className="flex items-center gap-2 text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={apenasIncluidos}
              onChange={(e) => setApenasIncluidos(e.target.checked)}
            />
            só os que entram
          </label>
        </div>

        {modelos.length ? (
          <Scroll>
            <div className="max-h-[65vh] overflow-y-auto">
              <table className="tnum w-full text-sm">
                <thead>
                  <tr>
                    <th className={TH}>entra?</th>
                    <th className={TH}>modelo</th>
                    {!source ? <th className={TH}>fonte</th> : null}
                    <th className={`${TH} text-right`}>contexto</th>
                    <th className={`${TH} text-right`}>{isText ? "entrada $/M" : "preço"}</th>
                    {isText ? <th className={`${TH} text-right`}>saída $/M</th> : null}
                    <th className={TH}>saída</th>
                    <th className={TH}>motivo</th>
                  </tr>
                </thead>
                <tbody>
                  {modelos.map((model) => (
                    <tr
                      key={`${model.source}:${model.slug}`}
                      style={{ opacity: model.incluido ? 1 : 0.5 }}
                    >
                      <td className={TD}>
                        <span className="flex gap-1">
                          <button
                            type="button"
                            title={model.marcacao === "fixado" ? "desfixar" : "fixar (sempre entra)"}
                            aria-label={`fixar ${model.slug}`}
                            className="cursor-pointer px-1"
                            style={{
                              color:
                                model.marcacao === "fixado"
                                  ? "var(--series-1)"
                                  : "var(--text-muted)",
                            }}
                            onClick={() =>
                              pin.mutate({
                                source: model.source,
                                slug: model.slug,
                                state: model.marcacao === "fixado" ? null : "fixado",
                              })
                            }
                          >
                            ★
                          </button>
                          <button
                            type="button"
                            title={model.marcacao === "oculto" ? "mostrar" : "ocultar (nunca entra)"}
                            aria-label={`ocultar ${model.slug}`}
                            className="cursor-pointer px-1"
                            style={{
                              color:
                                model.marcacao === "oculto"
                                  ? "var(--status-critical)"
                                  : "var(--text-muted)",
                            }}
                            onClick={() =>
                              pin.mutate({
                                source: model.source,
                                slug: model.slug,
                                state: model.marcacao === "oculto" ? null : "oculto",
                              })
                            }
                          >
                            ⦸
                          </button>
                        </span>
                      </td>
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
                        {(model.modalities.output ?? []).join(", ") || "—"}
                      </td>
                      <td className={`${TD} text-xs text-[var(--text-muted)]`}>
                        {model.motivo}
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
                      {change.pct === null
                        ? "—"
                        : `${change.pct > 0 ? "+" : ""}${change.pct.toFixed(1)}%`}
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
