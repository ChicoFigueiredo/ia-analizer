"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { ScatterPlot, type ScatterPoint } from "@/components/ScatterPlot";
import { Card, Empty, LogToggle, Mono, Scroll, Tag, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";
import { moneyAuto } from "@/lib/format";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";
const COMPACTO = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });

function formataValor(valor: number, unidade: string | null): string {
  if (unidade?.includes("taxa")) return `${(valor * 100).toFixed(1)}%`;
  if (unidade?.includes("USD")) {
    // Zero declarado é informação: o modelo é gratuito naquele gateway. Isso é
    // diferente de "a fonte não publicou", que nem chega a virar linha.
    return valor === 0 ? "grátis" : `$${valor.toFixed(valor < 1 ? 3 : 2)}`;
  }
  if (Math.abs(valor) >= 10_000) return COMPACTO.format(valor);
  if (Math.abs(valor) < 0.01 && valor !== 0) return valor.toExponential(2);
  return valor.toFixed(valor < 10 ? 3 : 0);
}

export default function LeaderboardsPage() {
  const { apiOffline } = useFilters();
  const [slug, setSlug] = useState<string | null>(null);
  const [log, setLog] = useState(false);

  const lista = useQuery({ queryKey: keys.leaderboards, queryFn: () => api.leaderboards() });
  const atual = slug ?? lista.data?.[0]?.slug ?? null;

  const board = useQuery({
    queryKey: keys.quadro(atual ?? ""),
    queryFn: () => api.quadro(atual as string),
    enabled: atual !== null,
  });

  if (apiOffline) return null;

  const dados = board.data;
  const linhas = dados?.linhas ?? [];
  const temCusto = linhas.some((l) => l.custo !== null);

  const pontos: ScatterPoint[] = linhas
    .filter((l) => l.custo !== null)
    .map((l) => ({
      key: `${l.chave ?? l.nome}-${l.configuracao ?? ""}`,
      label: `${l.nome}${l.configuracao ? ` ${l.configuracao}` : ""}`,
      // Configurações do mesmo modelo ligadas por linha: é assim que se lê
      // "esforço de raciocínio alto compensa o custo?".
      group: l.chave ?? l.nome,
      x: l.custo as number,
      y: l.valor,
      highlight: l.pareto,
      sub: l.procedencia.fonte as string,
      detail: [
        { label: dados?.unidade ?? "valor", value: formataValor(l.valor, dados?.unidade ?? null) },
        { label: "custo", value: moneyAuto(l.custo as number) },
        { label: "configuração", value: l.configuracao ?? "—" },
        { label: "fonte", value: String(l.procedencia.fonte ?? "—") },
      ],
    }));

  return (
    <div className="grid gap-6">
      <Card
        title="Leaderboards"
        subtitle={
          <>
            Não existe ranking universal. Cada leaderboard é um recorte com metodologia
            declarada em <Mono>leaderboards/*.yaml</Mono> — o que ordena, o que entra e o que
            fica de fora está escrito no arquivo, versionado em git.
          </>
        }
      >
        <div className="flex flex-wrap gap-2">
          {(lista.data ?? []).map((l) => (
            <button
              key={l.slug}
              type="button"
              className="field cursor-pointer text-xs"
              onClick={() => setSlug(l.slug)}
              style={
                l.slug === atual
                  ? {
                      borderColor: "var(--series-1)",
                      color: "var(--series-1)",
                      background: "color-mix(in srgb, var(--series-1) 10%, transparent)",
                    }
                  : undefined
              }
            >
              {l.nome}
            </button>
          ))}
          {(lista.data ?? []).length === 0 ? (
            <Empty>
              Nenhum leaderboard declarado. Crie um arquivo em <Mono>leaderboards/</Mono>.
            </Empty>
          ) : null}
        </div>
      </Card>

      {dados ? (
        <>
          <Card
            title={dados.nome}
            subtitle={
              <>
                {dados.descricao} · <Mono>v{dados.versao}</Mono> · origem:{" "}
                <Mono>{dados.origem}</Mono>
              </>
            }
            controls={
              temCusto ? (
                <LogToggle value={log} onChange={setLog} label="escala log no custo" />
              ) : null
            }
          >
            {pontos.length > 0 ? (
              <ScatterPlot
                points={pontos}
                logScale={log}
                formatX={moneyAuto}
                formatY={(v) => formataValor(v, dados.unidade)}
                xAxisLabel={`${dados.custo_unidade ?? "custo"} →`}
                yAxisLabel={`↑ ${dados.unidade ?? "melhor"}`}
                mutedLabel="dominado (existe alternativa igual ou melhor por menos)"
                empty="Nenhuma linha tem custo publicado."
              />
            ) : (
              <Empty>
                Este leaderboard não tem eixo de custo — a fonte não publica custo por
                resultado. A tabela abaixo continua válida.
              </Empty>
            )}

            {dados.avisos.map((aviso) => (
              <div key={aviso} className="mt-3">
                <Warning>{aviso}</Warning>
              </div>
            ))}
          </Card>

          <Card
            title="Tabela"
            subtitle="Cada linha aponta para a origem do número — leaderboard que não se audita é opinião formatada."
          >
            {linhas.length === 0 ? (
              <Empty>Sem dados para este recorte ainda.</Empty>
            ) : (
              <Scroll>
                <table className="tnum w-full text-sm">
                  <thead>
                    <tr>
                      <th className={`${TH} text-right`}>#</th>
                      <th className={TH}>modelo</th>
                      <th className={TH}>configuração</th>
                      <th className={`${TH} text-right`}>{dados.unidade ?? "valor"}</th>
                      <th className={`${TH} text-right`}>{dados.custo_unidade ?? "custo"}</th>
                      <th className={TH}>Pareto</th>
                      <th className={TH}>procedência</th>
                    </tr>
                  </thead>
                  <tbody>
                    {linhas.map((l) => (
                      <tr key={`${l.posicao}-${l.nome}-${l.configuracao ?? ""}`}>
                        <td className={`${TD} text-right`}>{l.posicao}</td>
                        <td className={TD}>
                          {l.release_id ? (
                            <Link href={`/modelo/${l.release_id}`} className="underline">
                              {l.nome}
                            </Link>
                          ) : (
                            <>
                              {l.nome}{" "}
                              <span className="text-xs text-[var(--text-muted)]">
                                (nome da fonte)
                              </span>
                            </>
                          )}
                        </td>
                        <td className={TD}>
                          {l.configuracao ? <Tag>{l.configuracao}</Tag> : "—"}
                        </td>
                        <td className={`${TD} text-right`}>
                          {formataValor(l.valor, dados.unidade)}
                        </td>
                        <td className={`${TD} text-right`}>
                          {l.custo === null
                            ? "—"
                            : dados.custo_unidade?.includes("milhão")
                              ? formataValor(l.custo, "USD")
                              : moneyAuto(l.custo)}
                        </td>
                        <td className={TD}>{l.pareto ? "★" : ""}</td>
                        <td className={`${TD} text-xs`}>
                          {l.procedencia.url ? (
                            <a
                              href={String(l.procedencia.url)}
                              target="_blank"
                              rel="noreferrer"
                              className="underline"
                            >
                              {String(l.procedencia.fonte)}
                            </a>
                          ) : (
                            String(l.procedencia.fonte ?? "—")
                          )}
                          {l.procedencia.artefato_sha256 ? (
                            <span className="ml-1 font-[family-name:var(--font-mono)] text-[var(--text-muted)]">
                              {String(l.procedencia.artefato_sha256).slice(0, 8)}
                            </span>
                          ) : null}
                          {l.procedencia.config_hash ? (
                            <span className="ml-1 font-[family-name:var(--font-mono)] text-[var(--text-muted)]">
                              {String(l.procedencia.config_hash).slice(0, 8)}
                            </span>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Scroll>
            )}
            {dados.atribuicao ? (
              <p className="mt-3 text-xs text-[var(--text-muted)]">{dados.atribuicao}</p>
            ) : null}
          </Card>
        </>
      ) : null}
    </div>
  );
}
