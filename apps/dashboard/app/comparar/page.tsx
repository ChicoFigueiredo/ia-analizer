"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { useFilters } from "@/app/providers";
import { BarList, type Bar } from "@/components/BarList";
import { Card, Empty, Mono, Scroll, Tag } from "@/components/ui";
import { api, keys } from "@/lib/api";
import { useParam, writeParam } from "@/lib/url-state";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";

const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
const MAX = 6;

const perMillion = (v: number | null) => (v === null ? "—" : `$${(v * 1e6).toFixed(2)}`);

export default function ComparePage() {
  const { apiOffline } = useFilters();
  const selecionadosParam = useParam("modelos");
  const [busca, setBusca] = useState("");

  const selecionados = useMemo(
    () => selecionadosParam.split(",").map((s) => s.trim()).filter(Boolean),
    [selecionadosParam],
  );
  const setSelecionados = (slugs: string[]) => writeParam("modelos", slugs.join(","));

  const catalogo = useQuery({
    queryKey: keys.catalog("", busca, true),
    queryFn: () => api.catalog({ search: busca || undefined, incluidos: true }),
  });

  const comparacao = useQuery({
    queryKey: keys.compare(selecionados),
    queryFn: () => api.compare(selecionados),
    enabled: selecionados.length > 0,
  });

  if (apiOffline) return null;

  const modelos = comparacao.data?.models ?? [];
  const sugestoes = (catalogo.data?.models ?? [])
    .filter((m) => !selecionados.includes(m.slug))
    .slice(0, 12);

  const barras = (
    campo: "price_prompt_usd" | "price_completion_usd" | "context_length",
    formato: (v: number | null) => string,
  ): Bar[] =>
    modelos
      .map((m) => ({
        key: m.slug,
        label: m.slug,
        value: (m[campo] ?? 0) as number,
        display: formato(m[campo] as number | null),
        highlight: true,
      }))
      .sort((a, b) => b.value - a.value);

  return (
    <div className="grid gap-6">
      <Card
        title="Comparar modelos"
        subtitle={
          <>
            Escolha até {MAX} modelos do catálogo. Só aparecem aqui os que a política deixa
            entrar — o que estiver oculto não é comparável por engano.
          </>
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          {selecionados.map((slug) => (
            <button
              key={slug}
              type="button"
              className="field flex cursor-pointer items-center gap-2 text-xs"
              onClick={() => setSelecionados(selecionados.filter((s) => s !== slug))}
              aria-label={`remover ${slug}`}
            >
              <span className="font-[family-name:var(--font-mono)]">{slug}</span>
              <span aria-hidden>×</span>
            </button>
          ))}
          {selecionados.length === 0 ? (
            <span className="text-sm text-[var(--text-muted)]">nenhum modelo escolhido</span>
          ) : null}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <input
            className="field min-w-64 flex-1"
            placeholder="buscar modelo para adicionar…"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            disabled={selecionados.length >= MAX}
          />
          {selecionados.length >= MAX ? (
            <span className="text-xs text-[var(--text-muted)]">
              limite de {MAX} — remova um para adicionar outro
            </span>
          ) : null}
        </div>

        {busca && selecionados.length < MAX ? (
          <div className="mt-3 flex flex-wrap gap-2">
            {sugestoes.map((m) => (
              <button
                key={`${m.source}:${m.slug}`}
                type="button"
                className="field cursor-pointer text-xs"
                onClick={() => {
                  setSelecionados([...selecionados, m.slug]);
                  setBusca("");
                }}
              >
                + <span className="font-[family-name:var(--font-mono)]">{m.slug}</span>
              </button>
            ))}
            {sugestoes.length === 0 ? (
              <span className="text-sm text-[var(--text-muted)]">nada encontrado</span>
            ) : null}
          </div>
        ) : null}
      </Card>

      {modelos.length === 0 ? (
        <Card>
          <Empty>
            Escolha ao menos um modelo. Os dados vêm do catálogo coletado — rode{" "}
            <Mono>bun run collect all</Mono> se estiver vazio.
          </Empty>
        </Card>
      ) : (
        <>
          <Card title="Especificações" subtitle="Fotografia mais recente do catálogo.">
            <Scroll>
              <table className="tnum w-full text-sm">
                <thead>
                  <tr>
                    <th className={TH}>campo</th>
                    {modelos.map((m) => (
                      <th key={m.slug} className={`${TH} text-right`}>
                        {m.slug}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td className={TD}>fonte</td>
                    {modelos.map((m) => (
                      <td key={m.slug} className={`${TD} text-right`}>
                        {m.source}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className={TD}>contexto</td>
                    {modelos.map((m) => (
                      <td key={m.slug} className={`${TD} text-right`}>
                        {m.context_length ? INT.format(m.context_length) : "—"}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className={TD}>entrada $/M</td>
                    {modelos.map((m) => (
                      <td key={m.slug} className={`${TD} text-right`}>
                        {perMillion(m.price_prompt_usd)}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className={TD}>saída $/M</td>
                    {modelos.map((m) => (
                      <td key={m.slug} className={`${TD} text-right`}>
                        {perMillion(m.price_completion_usd)}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className={TD}>entrada aceita</td>
                    {modelos.map((m) => (
                      <td key={m.slug} className={`${TD} text-right text-xs`}>
                        {(m.modalities.input ?? []).join(", ") || "—"}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className={TD}>saída</td>
                    {modelos.map((m) => (
                      <td key={m.slug} className={`${TD} text-right text-xs`}>
                        {(m.modalities.output ?? []).join(", ") || "—"}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className={TD}>parâmetros suportados</td>
                    {modelos.map((m) => (
                      <td key={m.slug} className={`${TD} text-right`}>
                        <span className="flex flex-wrap justify-end gap-1">
                          {m.supported_parameters.length
                            ? m.supported_parameters.map((p) => <Tag key={p}>{p}</Tag>)
                            : "—"}
                        </span>
                      </td>
                    ))}
                  </tr>
                </tbody>
              </table>
            </Scroll>
          </Card>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Preço de entrada" subtitle="USD por milhão de tokens.">
              <BarList bars={barras("price_prompt_usd", perMillion)} />
            </Card>
            <Card title="Preço de saída" subtitle="USD por milhão de tokens.">
              <BarList bars={barras("price_completion_usd", perMillion)} />
            </Card>
            <Card title="Janela de contexto" subtitle="Tokens.">
              <BarList
                bars={barras("context_length", (v) => (v ? INT.format(v) : "—"))}
              />
            </Card>
          </div>

          <Card
            title="Resultados externos"
            subtitle="Casamento por nome normalizado — sugestão, não identidade resolvida."
          >
            {comparacao.data?.external.length ? (
              <Scroll>
                <table className="tnum w-full text-sm">
                  <thead>
                    <tr>
                      <th className={TH}>modelo</th>
                      <th className={TH}>benchmark</th>
                      <th className={TH}>esforço</th>
                      <th className={TH}>métrica</th>
                      <th className={`${TH} text-right`}>valor</th>
                      <th className={`${TH} text-right`}>custo médio</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparacao.data.external
                      .slice()
                      .sort((a, b) => b.value - a.value)
                      .map((e, i) => (
                        <tr key={i}>
                          <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                            {e.slug}
                          </td>
                          <td className={TD}>{e.benchmark_name}</td>
                          <td className={TD}>
                            {e.reasoning_effort ? <Tag>{e.reasoning_effort}</Tag> : "—"}
                          </td>
                          <td className={TD}>{e.metric}</td>
                          <td className={`${TD} text-right`}>{e.value.toFixed(4)}</td>
                          <td className={`${TD} text-right`}>
                            {e.cost_usd_mean ? `$${e.cost_usd_mean.toFixed(2)}` : "—"}
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </Scroll>
            ) : (
              <Empty>
                Nenhum benchmark externo coletado casa com estes modelos pelo nome.
              </Empty>
            )}
          </Card>

          <Card
            title="Nas suas suites"
            subtitle="Execuções próprias em que estes modelos foram alvo."
          >
            {comparacao.data?.own.length ? (
              <Scroll>
                <table className="w-full text-sm">
                  <thead>
                    <tr>
                      <th className={TH}>modelo</th>
                      <th className={TH}>alvo</th>
                      <th className={TH}>suite</th>
                      <th className={TH}>execução</th>
                      <th className={TH}>config_hash</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparacao.data.own.map((o, i) => (
                      <tr key={i}>
                        <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                          {o.slug}
                        </td>
                        <td className={TD}>{o.target}</td>
                        <td className={TD}>
                          {o.suite} v{o.suite_version}
                        </td>
                        <td className={TD}>#{o.run_id}</td>
                        <td className={`${TD} font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]`}>
                          {o.config_hash.slice(0, 12)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Scroll>
            ) : (
              <Empty>
                Nenhuma execução própria usou estes modelos como alvo ainda.
              </Empty>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
