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

/** Rótulo e unidade de cada eixo oferecido pelo backend. */
type MetaDeEixo = {
  rotulo: string;
  dinheiro?: boolean;
  percentual?: boolean;
  /** Direção do "melhor". Sem isso a fronteira de Pareto aponta para o lado errado. */
  menorEMelhor?: boolean;
};

const EIXO: Record<string, MetaDeEixo> = {
  metrica: { rotulo: "métrica do recorte", percentual: true },
  score: { rotulo: "score composto" },
  custo_por_tarefa: { rotulo: "custo por tarefa", dinheiro: true, menorEMelhor: true },
  custo_por_sucesso: { rotulo: "custo por sucesso", dinheiro: true, menorEMelhor: true },
  custo_por_resposta: { rotulo: "custo por resposta", dinheiro: true, menorEMelhor: true },
  preco_entrada: { rotulo: "preço de entrada ($/M)", dinheiro: true, menorEMelhor: true },
  preco_saida: { rotulo: "preço de saída ($/M)", dinheiro: true, menorEMelhor: true },
  contexto: { rotulo: "janela de contexto" },
  parametros: { rotulo: "parâmetros" },
  tokens_de_saida: { rotulo: "tokens de saída", menorEMelhor: true },
  duracao_segundos: { rotulo: "duração (s)", menorEMelhor: true },
  passos_do_agente: { rotulo: "passos do agente", menorEMelhor: true },
  tarefas: { rotulo: "tarefas" },
  latencia_ms: { rotulo: "latência (ms)", menorEMelhor: true },
  ttft_ms: { rotulo: "TTFT (ms)", menorEMelhor: true },
  cobertura: { rotulo: "cobertura do perfil", percentual: true },
};

/**
 * Fronteira de Pareto nos eixos ESCOLHIDOS, respeitando a direção de cada um.
 *
 * A fronteira que o backend calcula é a do recorte (métrica × custo declarado).
 * Ao trocar o eixo, aquela marca passaria a apontar pontos que não são mais a
 * fronteira do que está na tela — uma estrela mentindo é pior que estrela
 * nenhuma.
 */
function fronteira(
  pontos: { key: string; x: number; y: number }[],
  eixoX: string,
  eixoY: string,
): Set<string> {
  const xMenor = EIXO[eixoX]?.menorEMelhor ?? false;
  const yMenor = EIXO[eixoY]?.menorEMelhor ?? false;
  const melhorOuIgual = (a: number, b: number, menor: boolean) => (menor ? a <= b : a >= b);
  const estritamenteMelhor = (a: number, b: number, menor: boolean) => (menor ? a < b : a > b);

  return new Set(
    pontos
      .filter(
        (p) =>
          !pontos.some(
            (o) =>
              o !== p &&
              melhorOuIgual(o.x, p.x, xMenor) &&
              melhorOuIgual(o.y, p.y, yMenor) &&
              (estritamenteMelhor(o.x, p.x, xMenor) || estritamenteMelhor(o.y, p.y, yMenor)),
          ),
      )
      .map((p) => p.key),
  );
}

function rotuloDoEixo(chave: string): string {
  return EIXO[chave]?.rotulo ?? chave.replace(/_/g, " ");
}

function formataEixo(valor: number, chave: string): string {
  const meta = EIXO[chave];
  if (meta?.percentual) return `${(valor * 100).toFixed(1)}%`;
  if (meta?.dinheiro) return valor < 1 ? `$${valor.toFixed(3)}` : `$${valor.toFixed(2)}`;
  if (Math.abs(valor) >= 10_000) return COMPACTO.format(valor);
  return valor.toFixed(valor < 10 ? 2 : 0);
}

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
  const [logY, setLogY] = useState(false);
  const [eixoX, setEixoX] = useState<string | null>(null);
  const [eixoY, setEixoY] = useState<string | null>(null);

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
  const disponiveis = dados?.eixos ?? [];

  // Padrão: o eixo do recorte contra o custo declarado. Escolher outro par é o
  // que permite perguntar "e se eu ordenar por custo por sucesso?".
  const padraoY = disponiveis.includes("metrica")
    ? "metrica"
    : disponiveis.includes("score")
      ? "score"
      : (disponiveis[0] ?? null);
  const padraoX =
    disponiveis.find((e) => e.startsWith("custo") || e.startsWith("preco")) ??
    disponiveis.find((e) => e !== padraoY) ??
    null;
  const x = (eixoX && disponiveis.includes(eixoX) ? eixoX : padraoX) as string | null;
  const y = (eixoY && disponiveis.includes(eixoY) ? eixoY : padraoY) as string | null;

  const brutos =
    x && y
      ? linhas
          .filter((l) => l.eixos[x] != null && l.eixos[y] != null)
          .map((l) => ({
            key: `${l.chave ?? l.nome}-${l.configuracao ?? ""}`,
            label: `${l.nome}${l.configuracao ? ` ${l.configuracao}` : ""}`,
            // Configurações do mesmo modelo ligadas por linha: é assim que se lê
            // "esforço de raciocínio alto compensa o custo?".
            group: l.chave ?? l.nome,
            x: l.eixos[x] as number,
            y: l.eixos[y] as number,
            // IC só quando a fonte publica, e só no eixo em que ele existe.
            yLow: y === "metrica" ? l.ic_low : null,
            yHigh: y === "metrica" ? l.ic_high : null,
            sub: l.procedencia.fonte as string,
            detail: [
              { label: rotuloDoEixo(y), value: formataEixo(l.eixos[y] as number, y) },
              { label: rotuloDoEixo(x), value: formataEixo(l.eixos[x] as number, x) },
              { label: "configuração", value: l.configuracao ?? "—" },
              { label: "fonte", value: String(l.procedencia.fonte ?? "—") },
            ],
          }))
      : [];
  const naFronteira = x && y ? fronteira(brutos, x, y) : new Set<string>();
  const pontos: ScatterPoint[] = brutos.map((p) => ({
    ...p,
    highlight: naFronteira.has(p.key),
  }));
  const semDado = linhas.length - pontos.length;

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
              <div className="flex flex-wrap items-center gap-3">
                <label className="flex items-center gap-1 text-xs text-[var(--text-secondary)]">
                  Y
                  <select
                    className="field text-xs"
                    value={y ?? ""}
                    onChange={(e) => setEixoY(e.target.value)}
                    aria-label="eixo vertical"
                  >
                    {disponiveis.map((chave) => (
                      <option key={chave} value={chave}>
                        {rotuloDoEixo(chave)}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex items-center gap-1 text-xs text-[var(--text-secondary)]">
                  X
                  <select
                    className="field text-xs"
                    value={x ?? ""}
                    onChange={(e) => setEixoX(e.target.value)}
                    aria-label="eixo horizontal"
                  >
                    {disponiveis.map((chave) => (
                      <option key={chave} value={chave}>
                        {rotuloDoEixo(chave)}
                      </option>
                    ))}
                  </select>
                </label>
                <LogToggle value={log} onChange={setLog} label="log em X" />
                <LogToggle value={logY} onChange={setLogY} label="log em Y" />
              </div>
            }
          >
            {pontos.length > 0 && x && y ? (
              <>
                <ScatterPlot
                  points={pontos}
                  logScale={log}
                  logY={logY}
                  formatX={(v) => formataEixo(v, x)}
                  formatY={(v) => formataEixo(v, y)}
                  xAxisLabel={`${rotuloDoEixo(x)} →`}
                  yAxisLabel={`↑ ${rotuloDoEixo(y)}`}
                  mutedLabel="dominado (existe alternativa igual ou melhor por menos)"
                  empty="Nenhuma linha tem os dois eixos publicados."
                />
                {semDado > 0 ? (
                  <p className="mt-2 text-xs text-[var(--text-muted)]">
                    {semDado} linha(s) fora do gráfico porque a fonte não publica um dos eixos
                    escolhidos — ausência não entra como zero.
                  </p>
                ) : null}
              </>
            ) : (
              <Empty>
                Nenhum par de eixos tem dado neste recorte. A tabela abaixo continua válida.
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
                      <th className={TH}>Pareto{x && y ? "" : " (do recorte)"}</th>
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
                        <td className={TD}>
                          {naFronteira.has(`${l.chave ?? l.nome}-${l.configuracao ?? ""}`)
                            ? "★"
                            : ""}
                        </td>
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
