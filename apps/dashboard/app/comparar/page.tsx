"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo, useState } from "react";

import { useFilters } from "@/app/providers";
import { BarList, type Bar } from "@/components/BarList";
import { Card, Empty, Mono, Scroll, Tag, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";
import { useParam, writeParam } from "@/lib/url-state";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";
const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
const USD = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 2,
});
const MAX = 20;

const TIPO: Record<string, string> = {
  token_entrada: "entrada",
  token_saida: "saída",
  token_raciocinio: "raciocínio",
  cache_leitura: "leitura de cache",
  cache_escrita: "escrita de cache",
  requisicao: "por requisição",
  busca_web: "busca web",
  imagem: "por imagem",
  video: "por segundo de vídeo",
};

function valorLegivel(componente: { valor: number; unidade: string } | undefined): string {
  if (!componente) return "—";
  if (componente.unidade === "usd_por_token") {
    return `$${(componente.valor * 1e6).toFixed(2)} /M`;
  }
  return `$${componente.valor}`;
}

export default function ComparePage() {
  const { apiOffline } = useFilters();
  const escolhidosParam = useParam("modelos");
  const [busca, setBusca] = useState("");
  const [soComuns, setSoComuns] = useState(false);
  const [cenario, setCenario] = useState("edulingo-conversa");

  const escolhidos = useMemo(
    () =>
      escolhidosParam
        .split(",")
        .map((s) => Number(s.trim()))
        .filter((n) => Number.isFinite(n) && n > 0),
    [escolhidosParam],
  );
  const setEscolhidos = (ids: number[]) => writeParam("modelos", ids.join(","));

  const catalogo = useQuery({
    queryKey: keys.models(busca),
    queryFn: () => api.models(busca || undefined),
    enabled: busca.length > 0,
  });
  const comparacao = useQuery({
    queryKey: keys.compareModels(escolhidos, soComuns),
    queryFn: () => api.compareModels(escolhidos, soComuns),
    enabled: escolhidos.length > 0,
  });
  const perfis = useQuery({
    queryKey: keys.scenarioProfiles,
    queryFn: () => api.scenarioProfiles(),
  });

  if (apiOffline) return null;

  const modelos = comparacao.data?.modelos ?? [];
  const comuns = comparacao.data?.componentes_comuns ?? [];
  const todos = comparacao.data?.componentes_todos ?? [];
  const linhasDePreco = soComuns ? comuns : todos;

  const sugestoes = (catalogo.data?.models ?? [])
    .filter((m) => !escolhidos.includes(m.id))
    .slice(0, 12);

  const barrasDeCenario: Bar[] = modelos
    .map((m) => {
      const custo = m.cenarios?.[cenario];
      return {
        key: m.chave,
        label: m.nome,
        value: custo?.total_usd ?? 0,
        // "parcial" no rótulo, não na cor: a cor de destaque significa "melhor"
        // no resto do painel, e aqui a barra destacada seria a mais cara.
        display: custo
          ? `${USD.format(custo.total_usd)}${custo.completo ? "" : " · parcial"}`
          : "sem preço",
        highlight: true,
      };
    })
    .filter((b) => b.value > 0)
    .sort((a, b) => a.value - b.value);

  const incompletos = modelos.filter(
    (m) => m.cenarios?.[cenario] && !m.cenarios[cenario].completo,
  );

  return (
    <div className="grid gap-6">
      <Card
        title="Comparar modelos"
        subtitle={
          <>
            Até {MAX} modelos, pela <strong>identidade canônica</strong> — a busca cobre o nome
            usado por qualquer fonte. Ausência nunca vira zero: campo que uma fonte não publica
            aparece como ausente.
          </>
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          {modelos.map((m) => (
            <button
              key={m.release_id}
              type="button"
              className="field flex cursor-pointer items-center gap-2 text-xs"
              onClick={() => setEscolhidos(escolhidos.filter((id) => id !== m.release_id))}
              aria-label={`remover ${m.nome}`}
            >
              <span>{m.nome}</span>
              <span aria-hidden>×</span>
            </button>
          ))}
          {escolhidos.length === 0 ? (
            <span className="text-sm text-[var(--text-muted)]">nenhum modelo escolhido</span>
          ) : null}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <input
            className="field min-w-64 flex-1"
            placeholder="buscar por nome de qualquer fonte…"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            disabled={escolhidos.length >= MAX}
          />
          <span className="text-xs text-[var(--text-muted)]">
            {escolhidos.length}/{MAX}
          </span>
        </div>

        {busca && escolhidos.length < MAX ? (
          <div className="mt-3 flex flex-wrap gap-2">
            {sugestoes.map((m) => (
              <button
                key={m.id}
                type="button"
                className="field cursor-pointer text-xs"
                onClick={() => {
                  setEscolhidos([...escolhidos, m.id]);
                  setBusca("");
                }}
              >
                + {m.display_name}{" "}
                <span className="text-[var(--text-muted)]">{m.canonical_key}</span>
              </button>
            ))}
            {sugestoes.length === 0 ? (
              <span className="text-sm text-[var(--text-muted)]">nada encontrado</span>
            ) : null}
          </div>
        ) : null}

        {(comparacao.data?.avisos ?? []).map((aviso) => (
          <div key={aviso} className="mt-3">
            <Warning>{aviso}</Warning>
          </div>
        ))}
      </Card>

      {modelos.length === 0 ? (
        <Card>
          <Empty>
            Escolha ao menos um modelo. Se a busca não encontra nada, rode{" "}
            <Mono>bun run identity:backfill</Mono>.
          </Empty>
        </Card>
      ) : (
        <>
          <Card title="Identidade e capacidade">
            <Scroll>
              <table className="tnum w-full text-sm">
                <thead>
                  <tr>
                    <th className={TH}>campo</th>
                    {modelos.map((m) => (
                      <th key={m.release_id} className={`${TH} text-right`}>
                        <Link href={`/modelo/${m.release_id}`} className="underline">
                          {m.nome}
                        </Link>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[
                    ["chave canônica", (m: (typeof modelos)[number]) => m.chave],
                    ["fabricante", (m: (typeof modelos)[number]) => m.creator],
                    [
                      "contexto",
                      (m: (typeof modelos)[number]) =>
                        m.contexto ? INT.format(m.contexto) : "—",
                    ],
                    [
                      "pesos abertos",
                      (m: (typeof modelos)[number]) =>
                        m.open_weight === null ? "—" : m.open_weight ? "sim" : "não",
                    ],
                    ["licença", (m: (typeof modelos)[number]) => m.licenca ?? "—"],
                    [
                      "parâmetros",
                      (m: (typeof modelos)[number]) =>
                        m.parametros ? `${(m.parametros / 1e9).toFixed(1)} B` : "—",
                    ],
                    [
                      "providers",
                      (m: (typeof modelos)[number]) =>
                        m.providers.length ? `${m.endpoints} (${m.providers.length})` : "—",
                    ],
                    [
                      "quantizações",
                      (m: (typeof modelos)[number]) => m.quantizacoes.join(", ") || "—",
                    ],
                    [
                      "nomes conhecidos",
                      (m: (typeof modelos)[number]) => `${m.aliases} em ${m.fontes.length} fontes`,
                    ],
                  ].map(([rotulo, ler]) => (
                    <tr key={rotulo as string}>
                      <td className={TD}>{rotulo as string}</td>
                      {modelos.map((m) => (
                        <td key={m.release_id} className={`${TD} text-right text-xs`}>
                          {(ler as (x: typeof m) => string)(m)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroll>
          </Card>

          <Card
            title="Preço por componente"
            subtitle="Cada linha é uma unidade declarada pela fonte. Nada é convertido entre grandezas."
            controls={
              <label className="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={soComuns}
                  onChange={(e) => setSoComuns(e.target.checked)}
                />
                só campos comuns a todos
              </label>
            }
          >
            {linhasDePreco.length === 0 ? (
              <Empty>
                {soComuns
                  ? "Nenhum componente é publicado para todos os modelos escolhidos."
                  : "Nenhum preço com unidade declarada. Rode o backfill de preços."}
              </Empty>
            ) : (
              <Scroll>
                <table className="tnum w-full text-sm">
                  <thead>
                    <tr>
                      <th className={TH}>componente</th>
                      {modelos.map((m) => (
                        <th key={m.release_id} className={`${TH} text-right`}>
                          {m.nome}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {linhasDePreco.map((tipo) => (
                      <tr key={tipo}>
                        <td className={TD}>{TIPO[tipo] ?? tipo}</td>
                        {modelos.map((m) => (
                          <td key={m.release_id} className={`${TD} text-right`}>
                            {valorLegivel(m.componentes[tipo])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Scroll>
            )}
          </Card>

          <Card
            title="Custo mensal por cenário"
            subtitle="Preço anunciado × volume declarado, do mais barato para o mais caro. `parcial` = a fonte não publica todos os componentes deste cenário."
            controls={
              <select
                className="field text-xs"
                value={cenario}
                onChange={(e) => setCenario(e.target.value)}
                aria-label="cenário de uso"
              >
                {(perfis.data ?? []).map((p) => (
                  <option key={p.slug} value={p.slug}>
                    {p.nome}
                  </option>
                ))}
              </select>
            }
          >
            {barrasDeCenario.length === 0 ? (
              <Empty>Nenhum dos modelos escolhidos tem preço para este cenário.</Empty>
            ) : (
              <>
                <BarList bars={barrasDeCenario} />
                {incompletos.length > 0 ? (
                  <div className="mt-3">
                    <Warning>
                      {incompletos.map((m) => m.nome).join(", ")}:{" "}
                      {incompletos.length === 1 ? "o total não inclui" : "os totais não incluem"}{" "}
                      componentes que a fonte não publica. Tratar ausência como zero produziria
                      um ranking errado.
                    </Warning>
                  </div>
                ) : null}
              </>
            )}
          </Card>

          <Card
            title="Benchmarks externos"
            subtitle="Resultados de terceiros, já ligados pela identidade canônica — não por semelhança de nome."
          >
            {modelos.every((m) => m.externos.length === 0) ? (
              <Empty>Nenhum benchmark externo coletado menciona estes modelos.</Empty>
            ) : (
              <Scroll>
                <table className="tnum w-full text-sm">
                  <thead>
                    <tr>
                      <th className={TH}>modelo</th>
                      <th className={TH}>benchmark</th>
                      <th className={TH}>métrica</th>
                      <th className={TH}>esforço</th>
                      <th className={`${TH} text-right`}>valor</th>
                      <th className={`${TH} text-right`}>custo médio</th>
                    </tr>
                  </thead>
                  <tbody>
                    {modelos.flatMap((m) =>
                      m.externos.map((e, i) => (
                        <tr key={`${m.release_id}-${i}`}>
                          <td className={TD}>{m.nome}</td>
                          <td className={TD}>{e.benchmark_nome}</td>
                          <td className={TD}>{e.metrica}</td>
                          <td className={TD}>{e.esforco ? <Tag>{e.esforco}</Tag> : "—"}</td>
                          <td className={`${TD} text-right`}>{e.valor.toFixed(4)}</td>
                          <td className={`${TD} text-right`}>
                            {e.custo_medio ? USD.format(e.custo_medio) : "—"}
                          </td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </Scroll>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
