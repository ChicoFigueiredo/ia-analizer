"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { ScatterPlot, markPareto, type ScatterPoint } from "@/components/ScatterPlot";
import { BarList, type Bar } from "@/components/BarList";
import { Card, Empty, LogToggle, Mono, Scroll, Tag } from "@/components/ui";
import { api, keys } from "@/lib/api";
import { moneyAuto, num } from "@/lib/format";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] whitespace-nowrap";

const usd = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined ? "—" : `$${v.toFixed(d)}`;

export default function ExternalBenchmarksPage() {
  const { apiOffline } = useFilters();
  const [logScale, setLogScale] = useState(false);
  const [slug, setSlug] = useState<string | null>(null);
  const [metric, setMetric] = useState("pass_at_1");

  const list = useQuery({ queryKey: keys.benchmarks, queryFn: api.benchmarks });
  const active = slug ?? list.data?.[0]?.slug ?? null;

  const detail = useQuery({
    queryKey: keys.benchmark(active ?? "", metric),
    queryFn: () => api.benchmark(active as string, metric),
    enabled: Boolean(active),
  });

  if (apiOffline) return null;
  if (list.data && list.data.length === 0) {
    return (
      <Card title="Benchmarks externos">
        <Empty>
          Nada coletado ainda. Rode <Mono>bun run collect deepswe</Mono>.
        </Empty>
      </Card>
    );
  }

  const data = detail.data;
  const observations = data?.observations ?? [];

  // Pareto calculado aqui: custo menor e nota maior. A fonte publica os
  // numeros, não a fronteira.
  const withCost = observations.filter((o) => o.cost_usd_mean !== null);
  const pareto = markPareto(
    withCost.map((o) => ({ x: o.cost_usd_mean as number, y: o.value })),
  );
  const paretoKeys = new Set(
    withCost.filter((_, i) => pareto[i]).map((o) => o.config_label ?? o.source_model_ref),
  );

  const points: ScatterPoint[] = withCost.map((o) => ({
    key: o.config_label ?? o.source_model_ref,
    label: o.reasoning_effort
      ? `${o.source_model_ref} · ${o.reasoning_effort}`
      : o.source_model_ref,
    // Ligar configurações do mesmo modelo é o que responde "esforço alto
    // compensa?" — a resposta está na inclinação da linha.
    group: o.source_model_ref,
    x: o.cost_usd_mean as number,
    y: o.value,
    highlight: paretoKeys.has(o.config_label ?? o.source_model_ref),
    sub: o.harness ? `harness ${o.harness}` : undefined,
    detail: [
      { label: data?.metric ?? "score", value: num(o.value, 4) },
      { label: "custo médio", value: usd(o.cost_usd_mean) },
      {
        label: "IC 95%",
        value:
          o.ci_low !== null && o.ci_high !== null
            ? `±${((o.ci_high - o.ci_low) / 2).toFixed(3)}`
            : "—",
      },
      { label: "passos", value: o.agent_steps_mean ? o.agent_steps_mean.toFixed(0) : "—" },
    ],
  }));

  // Custo por sucesso só faz sentido quando a métrica é uma taxa: dividir custo
  // por um score numa escala arbitrária produziria um número sem unidade.
  const ehTaxa = observations.every((o) => o.unit === "ratio" || o.unit === null);
  const custoPorSucesso: Bar[] = ehTaxa
    ? withCost
        .filter((o) => o.value > 0)
        .map((o) => {
          const valor = (o.cost_usd_mean as number) / o.value;
          return {
            key: o.config_label ?? o.source_model_ref,
            label: o.source_model_ref,
            sub: o.reasoning_effort ? `esforço ${o.reasoning_effort}` : undefined,
            value: valor,
            display: `$${valor.toFixed(2)}`,
            highlight: false,
          };
        })
        .sort((a, b) => a.value - b.value)
        .map((bar, i) => ({ ...bar, highlight: i < 5 }))
    : [];

  return (
    <div className="grid gap-6">
      <Card title="Benchmarks externos" subtitle="Dados coletados de fontes públicas.">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <label className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)]">benchmark</span>
            <select
              className="field"
              value={active ?? ""}
              onChange={(e) => {
                setSlug(e.target.value);
                setMetric("pass_at_1");
              }}
            >
              {list.data?.map((b) => (
                <option key={b.slug} value={b.slug}>
                  {b.name} · {b.observations} observações
                </option>
              ))}
            </select>
          </label>
          {data ? (
            <label className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)]">métrica</span>
              <select
                className="field"
                value={metric}
                onChange={(e) => setMetric(e.target.value)}
              >
                {data.metrics_available.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
        </div>

        {data ? (
          <p className="mt-3 text-xs text-[var(--text-secondary)]">
            {data.name} · versão <Mono>{data.version}</Mono>
            {data.task_count ? <> · {data.task_count} tarefas</> : null}
            {data.generated_at ? <> · gerado em {data.generated_at.slice(0, 19)}</> : null}
            {data.attribution_text ? <> — {data.attribution_text}</> : null}{" "}
            {data.official_url ? (
              <a
                href={data.official_url}
                target="_blank"
                rel="noreferrer"
                style={{ color: "var(--series-1)" }}
              >
                fonte
              </a>
            ) : null}
          </p>
        ) : null}
      </Card>

      {data ? (
        <>
          <Card
            title={`${data.metric} × custo`}
            controls={<LogToggle value={logScale} onChange={setLogScale} />}
            subtitle={
              <>
                Cada ponto é uma <strong>configuração</strong> — modelo + harness + esforço
                de raciocínio — e não um modelo. A linha liga configurações do mesmo modelo:
                a inclinação dela é a resposta para “esforço alto compensa o custo?”.
                Passe o mouse num ponto para ver qual é; a tabela abaixo traz todos.
              </>
            }
          >
            <ScatterPlot
              points={points}
              logScale={logScale}
              yDomain={[0, 1]}
              formatX={moneyAuto}
              formatY={(v) => v.toFixed(2)}
              xAxisLabel="custo médio por tarefa →"
              yAxisLabel={`↑ ${data.metric}`}
              mutedLabel="dominado (existe configuração igual ou melhor por menos)"
              empty="Esta métrica não tem custo associado para desenhar."
            />
          </Card>

          {custoPorSucesso.length ? (
            <Card
              title="Custo por tarefa resolvida"
              subtitle={
                <>
                  <Mono>custo médio ÷ {data.metric}</Mono> — o que cada acerto custa de fato.
                  Difere do custo médio: barato que erra muito sai caro. Menor é melhor.
                </>
              }
            >
              <BarList bars={custoPorSucesso} />
            </Card>
          ) : null}

          <Card
            title="Resultados"
            subtitle={data.unit_note ?? undefined}
          >
            <Scroll>
              <table className="tnum w-full text-sm">
                <thead>
                  <tr>
                    <th className={TH}>#</th>
                    <th className={TH}>modelo (nome da fonte)</th>
                    <th className={TH}>esforço</th>
                    <th className={`${TH} text-right`}>{data.metric}</th>
                    <th className={`${TH} text-right`}>IC 95%</th>
                    <th className={`${TH} text-right`}>custo médio</th>
                    <th className={`${TH} text-right`}>passos</th>
                    <th className={`${TH} text-right`}>tokens saída</th>
                    <th className={TH}>≈ catálogo local</th>
                  </tr>
                </thead>
                <tbody>
                  {observations.map((o, i) => (
                    <tr key={o.config_label ?? `${o.source_model_ref}-${i}`}>
                      <td className={TD}>{i + 1}</td>
                      <td className={TD}>{o.source_model_ref}</td>
                      <td className={TD}>
                        {o.reasoning_effort ? <Tag>{o.reasoning_effort}</Tag> : "—"}
                      </td>
                      <td className={`${TD} text-right`}>{num(o.value, 4)}</td>
                      <td className={`${TD} text-right text-[var(--text-muted)]`}>
                        {o.ci_low !== null && o.ci_high !== null
                          ? `±${((o.ci_high - o.ci_low) / 2).toFixed(3)}`
                          : "—"}
                      </td>
                      <td className={`${TD} text-right`}>{usd(o.cost_usd_mean)}</td>
                      <td className={`${TD} text-right`}>
                        {o.agent_steps_mean ? o.agent_steps_mean.toFixed(0) : "—"}
                      </td>
                      <td className={`${TD} text-right`}>
                        {o.output_tokens_mean
                          ? Math.round(o.output_tokens_mean).toLocaleString("pt-BR")
                          : "—"}
                      </td>
                      <td className={`${TD} font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]`}>
                        {o.catalog_match ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroll>
          </Card>

          <Card title="Procedência e limites">
            <ul className="grid gap-2 text-xs text-[var(--text-secondary)]">
              <li>
                Os nomes na coluna “modelo” são os <strong>da fonte</strong>, sem tradução.
                A coluna <Mono>≈ catálogo local</Mono> é sugestão por nome normalizado —
                não é identidade resolvida, e não deve ser usada para afirmar que os dois
                registros são o mesmo release.
              </li>
              <li>
                Estes números <strong>não são comparáveis</strong> com os das suas suites:
                harness, tarefas e metodologia são outros. Ficam em telas separadas de
                propósito.
              </li>
              {observations[0] ? (
                <li>
                  Artefato bruto: <Mono>{observations[0].artifact_path}</Mono> · sha256{" "}
                  <Mono>{observations[0].artifact_sha256.slice(0, 16)}</Mono> ·{" "}
                  <a
                    href={observations[0].source_url}
                    target="_blank"
                    rel="noreferrer"
                    style={{ color: "var(--series-1)" }}
                  >
                    URL de origem
                  </a>
                </li>
              ) : null}
              {data.methodology ? <li>{data.methodology}</li> : null}
            </ul>
          </Card>
        </>
      ) : null}
    </div>
  );
}
