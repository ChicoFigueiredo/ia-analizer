"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { use, useState } from "react";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Scroll, Tag, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";
const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
// Dinheiro fica em formato en-US no painel inteiro ($1,234.56). Misturar com o
// separador pt-BR na mesma tela faz "$2.205" parecer dois dólares e vinte.
const USD = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 2,
});

const perMilhao = (v: number | null) => (v === null ? "—" : `$${(v * 1e6).toFixed(2)}`);

function Campo({ rotulo, valor }: { rotulo: string; valor: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-[var(--text-muted)]">{rotulo}</dt>
      <dd className="text-sm">{valor ?? "—"}</dd>
    </div>
  );
}

/** Rótulos legíveis para os tipos de componente de preço. */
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
  audio_saida: "áudio gerado",
  audio_entrada: "áudio transcrito",
};

function valorLegivel(componente: { valor: number; unidade: string }): string {
  if (componente.unidade === "usd_por_token") {
    return `$${(componente.valor * 1e6).toFixed(2)} / M tokens`;
  }
  if (componente.unidade === "usd_por_requisicao") return `$${componente.valor} / requisição`;
  if (componente.unidade === "usd_por_geracao") return `$${componente.valor} / geração`;
  if (componente.unidade === "usd_por_imagem") return `$${componente.valor} / imagem`;
  return `$${componente.valor} · ${componente.unidade}`;
}

/**
 * Preço com a unidade que a fonte usa — nunca convertido à força.
 *
 * Duas colunas de token descrevem texto e mais nada: imagem cobra por imagem,
 * vídeo por segundo, TTS por caractere. Converter entre grandezas produziria um
 * número que parece comparável e não é.
 */
function Precos({ releaseId }: { releaseId: number }) {
  const precos = useQuery({
    queryKey: keys.prices(releaseId),
    queryFn: () => api.prices(releaseId),
    enabled: Number.isFinite(releaseId),
  });
  const perfis = useQuery({
    queryKey: keys.scenarioProfiles,
    queryFn: () => api.scenarioProfiles(),
  });
  const [perfil, setPerfil] = useState("edulingo-conversa");
  const custo = useQuery({
    queryKey: keys.scenarioCost(perfil, [releaseId]),
    queryFn: () => api.scenarioCost({ perfil, releases: [releaseId] }),
    enabled: Number.isFinite(releaseId),
  });

  const leituras = precos.data?.atual ?? [];
  const doModelo = leituras.filter((l) => l.escopo === "modelo");
  const simulacao = custo.data?.modelos?.[0];

  return (
    <Card
      title="Preço por unidade"
      subtitle="Cada componente com a unidade que a fonte publica. Nada é convertido entre grandezas — preço por imagem não vira preço por token."
    >
      {leituras.length === 0 ? (
        <Empty>
          Nenhum preço com unidade declarada ainda. Rode{" "}
          <Mono>bun run obsv catalog prices-backfill</Mono>.
        </Empty>
      ) : (
        <Scroll>
          <table className="tnum w-full text-sm">
            <thead>
              <tr>
                <th className={TH}>fonte</th>
                <th className={TH}>escopo</th>
                <th className={TH}>componente</th>
                <th className={`${TH} text-right`}>valor</th>
                <th className={TH}>condições</th>
                <th className={TH}>observado em</th>
              </tr>
            </thead>
            <tbody>
              {leituras.flatMap((leitura) =>
                leitura.componentes.map((componente) => (
                  <tr key={`${leitura.id}-${componente.tipo}-${componente.unidade}`}>
                    <td className={TD}>
                      <Tag>{leitura.fonte ?? "—"}</Tag>
                    </td>
                    <td className={`${TD} text-xs`}>
                      {leitura.endpoint ? `${leitura.provider} · ${leitura.endpoint}` : "modelo"}
                    </td>
                    <td className={TD}>{TIPO[componente.tipo] ?? componente.tipo}</td>
                    <td className={`${TD} text-right`}>{valorLegivel(componente)}</td>
                    <td className={`${TD} text-xs`}>
                      {Object.entries(componente.condicoes ?? {})
                        .map(([k, v]) => `${k}=${v}`)
                        .join(", ") || "—"}
                    </td>
                    <td className={`${TD} text-xs`}>{leitura.observado_em.slice(0, 19)}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </Scroll>
      )}

      {doModelo.length > 0 ? (
        <div className="mt-6 border-t border-[var(--border)] pt-4">
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="eyebrow">Quanto custaria por mês</h3>
            <select
              className="field text-xs"
              value={perfil}
              onChange={(e) => setPerfil(e.target.value)}
              aria-label="perfil de uso"
            >
              {(perfis.data ?? []).map((p) => (
                <option key={p.slug} value={p.slug}>
                  {p.nome}
                </option>
              ))}
            </select>
          </div>

          {simulacao?.sem_preco ? (
            <Empty>{simulacao.motivo}</Empty>
          ) : simulacao ? (
            <div className="mt-3">
              <p className="tnum text-2xl font-semibold">
                {USD.format(simulacao.total_usd ?? 0)}
                <span className="ml-2 text-sm font-normal text-[var(--text-muted)]">
                  / mês · preço anunciado
                </span>
              </p>
              <ul className="mt-2 flex flex-wrap gap-4 text-xs text-[var(--text-secondary)]">
                {Object.entries(simulacao.por_componente ?? {}).map(([tipo, valor]) => (
                  <li key={tipo}>
                    {TIPO[tipo] ?? tipo}: <strong>{USD.format(valor)}</strong>
                  </li>
                ))}
              </ul>
              {simulacao.completo ? null : (
                <div className="mt-3">
                  <Warning>
                    Cobertura de {Math.round((simulacao.cobertura ?? 0) * 100)}%. Falta:{" "}
                    {(simulacao.faltando ?? []).join("; ")}. O total <strong>não</strong> inclui
                    esses itens — tratar ausência como zero produziria um total errado.
                  </Warning>
                </div>
              )}
            </div>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}

export default function PerfilDoModelo({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const releaseId = Number(id);
  const { apiOffline } = useFilters();

  const perfil = useQuery({
    queryKey: keys.model(releaseId),
    queryFn: () => api.model(releaseId),
    enabled: Number.isFinite(releaseId),
  });

  if (apiOffline) return null;
  const dados = perfil.data;
  if (!dados) {
    return (
      <Card>
        <Empty>
          {perfil.isLoading ? "carregando…" : "Modelo não encontrado."}{" "}
          <Link href="/modelos" className="underline">
            voltar para a lista
          </Link>
        </Empty>
      </Card>
    );
  }

  return (
    <div className="grid gap-6">
      <Card title="Identidade" subtitle={<Mono>{dados.canonical_key}</Mono>}>
        <h1 className="text-xl font-semibold">{dados.display_name}</h1>
        <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Campo rotulo="fabricante" valor={dados.creator_nome} />
          <Campo rotulo="família" valor={dados.family_nome} />
          <Campo rotulo="versão" valor={dados.version_label} />
          <Campo rotulo="data do release" valor={dados.release_date} />
          <Campo
            rotulo="contexto"
            valor={dados.context_length ? INT.format(dados.context_length) : null}
          />
          <Campo
            rotulo="pesos abertos"
            valor={dados.open_weight === null ? null : dados.open_weight ? "sim" : "não"}
          />
          <Campo rotulo="licença" valor={dados.license} />
          <Campo rotulo="identidade criada por" valor={dados.criado_por} />
        </dl>
      </Card>

      <Card
        title="Aliases"
        subtitle="Todo nome que cada fonte usa para este modelo — nenhum é descartado, e o método do casamento fica visível."
      >
        <Scroll>
          <table className="w-full text-sm">
            <thead>
              <tr>
                <th className={TH}>fonte</th>
                <th className={TH}>nome na fonte</th>
                <th className={TH}>método</th>
                <th className={`${TH} text-right`}>confiança</th>
                <th className={TH}>revisão</th>
                <th className={TH}>fora da identidade</th>
              </tr>
            </thead>
            <tbody>
              {dados.aliases.map((alias) => (
                <tr key={alias.id}>
                  <td className={TD}>
                    <Tag>{alias.fonte}</Tag>
                  </td>
                  <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                    {alias.alias}
                    {alias.temporal ? <span className="ml-2 text-[11px]">(temporal)</span> : null}
                  </td>
                  <td className={TD}>{alias.metodo ?? "—"}</td>
                  <td className={`${TD} tnum text-right`}>
                    {alias.confianca === null ? "—" : alias.confianca.toFixed(2)}
                  </td>
                  <td className={TD}>
                    {alias.revisao}
                    {alias.revisado_por ? (
                      <span className="text-[var(--text-muted)]"> · {alias.revisado_por}</span>
                    ) : null}
                  </td>
                  <td className={`${TD} text-xs`}>
                    {Object.entries(alias.fora_da_identidade ?? {})
                      .map(([k, v]) => `${k}=${v}`)
                      .join(", ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroll>
      </Card>

      <Card
        title="Quem serve este modelo"
        subtitle="Provider, região, quantização e preço são do endpoint — não do modelo. O mesmo modelo sai de vários lugares por preços diferentes."
      >
        {dados.endpoints.length === 0 ? (
          <Empty>
            Nenhum endpoint coletado. Rode <Mono>bun run collect openrouter-endpoints</Mono>.
          </Empty>
        ) : (
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>provider</th>
                  <th className={TH}>endpoint</th>
                  <th className={TH}>região</th>
                  <th className={TH}>quantização</th>
                  <th className={`${TH} text-right`}>contexto</th>
                  <th className={`${TH} text-right`}>entrada $/M</th>
                  <th className={`${TH} text-right`}>saída $/M</th>
                  <th className={`${TH} text-right`}>uptime 30m</th>
                  <th className={TH}>serve</th>
                </tr>
              </thead>
              <tbody>
                {dados.endpoints.map((e) => (
                  <tr key={e.id}>
                    <td className={TD}>{e.provider}</td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {e.endpoint_id}
                    </td>
                    <td className={TD}>{e.regiao ?? "—"}</td>
                    <td className={TD}>
                      {e.quantizacao ? <Tag>{e.quantizacao}</Tag> : "—"}
                    </td>
                    <td className={`${TD} text-right`}>
                      {e.contexto ? INT.format(e.contexto) : "—"}
                    </td>
                    <td className={`${TD} text-right`}>{perMilhao(e.entrada_usd)}</td>
                    <td className={`${TD} text-right`}>{perMilhao(e.saida_usd)}</td>
                    <td className={`${TD} text-right`}>
                      {e.uptime_30m === null ? "—" : `${e.uptime_30m.toFixed(1)}%`}
                    </td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {e.serve ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        )}
        <p className="mt-3 text-xs text-[var(--text-muted)]">
          Latência e throughput ficam vazios porque a fonte não os publica nesta rota —
          preferimos a lacuna visível a um número inventado.
        </p>
      </Card>

      <Card
        title="Catálogo"
        subtitle="Fotografias coletadas, por fonte. Preço anunciado — o custo real vem da telemetria das suas execuções."
      >
        {dados.catalogo.length === 0 ? (
          <Empty>Nenhuma fotografia de catálogo vinculada a este modelo.</Empty>
        ) : (
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>fonte</th>
                  <th className={TH}>slug</th>
                  <th className={`${TH} text-right`}>contexto</th>
                  <th className={`${TH} text-right`}>entrada $/M</th>
                  <th className={`${TH} text-right`}>saída $/M</th>
                  <th className={TH}>saída</th>
                  <th className={TH}>observado em</th>
                </tr>
              </thead>
              <tbody>
                {dados.catalogo.map((linha, i) => (
                  <tr key={i}>
                    <td className={TD}>
                      <Tag>{linha.fonte}</Tag>
                    </td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {linha.slug}
                    </td>
                    <td className={`${TD} text-right`}>
                      {linha.contexto ? INT.format(linha.contexto) : "—"}
                    </td>
                    <td className={`${TD} text-right`}>{perMilhao(linha.entrada_usd)}</td>
                    <td className={`${TD} text-right`}>{perMilhao(linha.saida_usd)}</td>
                    <td className={`${TD} text-xs`}>
                      {(linha.modalidades?.output ?? []).join(", ") || "—"}
                    </td>
                    <td className={`${TD} text-xs`}>{linha.observado_em.slice(0, 19)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        )}
      </Card>

      {dados.repositorios.length > 0 ? (
        <Card
          title="Pesos abertos"
          subtitle="Repositórios no Hugging Face. Cada fotografia guarda o commit — `main` de hoje não é o `main` de ontem."
        >
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>repositório</th>
                  <th className={TH}>commit</th>
                  <th className={TH}>licença</th>
                  <th className={`${TH} text-right`}>parâmetros</th>
                  <th className={`${TH} text-right`}>downloads</th>
                  <th className={TH}>idiomas</th>
                  <th className={TH}>linhagem</th>
                </tr>
              </thead>
              <tbody>
                {dados.repositorios.map((r) => (
                  <tr key={r.repo_id}>
                    <td className={TD}>
                      <a
                        href={`https://huggingface.co/${r.repo_id}`}
                        target="_blank"
                        rel="noreferrer"
                        className="font-[family-name:var(--font-mono)] text-xs underline"
                      >
                        {r.repo_id}
                      </a>
                    </td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {r.revision.slice(0, 10)}
                    </td>
                    <td className={TD}>{r.licenca ?? "—"}</td>
                    <td className={`${TD} text-right`}>
                      {r.parametros ? `${(r.parametros / 1e9).toFixed(1)} B` : "—"}
                    </td>
                    <td className={`${TD} text-right`}>
                      {r.downloads ? INT.format(r.downloads) : "—"}
                    </td>
                    <td className={`${TD} text-xs`}>{r.idiomas.join(", ") || "—"}</td>
                    <td className={`${TD} text-xs`}>
                      {r.base_model.length
                        ? `${r.base_model_relation ?? "deriva de"}: ${r.base_model.join(", ")}`
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        </Card>
      ) : null}

      <Precos releaseId={releaseId} />

      <Card
        title="Benchmarks externos"
        subtitle="Resultados publicados por terceiros. Cada linha aponta para o artefato bruto de onde o número veio."
      >
        {dados.externos.length === 0 ? (
          <Empty>Nenhum benchmark externo coletado menciona este modelo.</Empty>
        ) : (
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>benchmark</th>
                  <th className={TH}>métrica</th>
                  <th className={`${TH} text-right`}>valor</th>
                  <th className={TH}>esforço</th>
                  <th className={TH}>harness</th>
                  <th className={`${TH} text-right`}>custo médio</th>
                  <th className={TH}>nome na fonte</th>
                  <th className={TH}>artefato</th>
                </tr>
              </thead>
              <tbody>
                {dados.externos.map((linha, i) => (
                  <tr key={i}>
                    <td className={TD}>{linha.benchmark_nome}</td>
                    <td className={TD}>{linha.metrica}</td>
                    <td className={`${TD} text-right`}>{linha.valor.toFixed(4)}</td>
                    <td className={TD}>{linha.esforco ? <Tag>{linha.esforco}</Tag> : "—"}</td>
                    <td className={`${TD} text-xs`}>{linha.harness ?? "—"}</td>
                    <td className={`${TD} text-right`}>
                      {linha.custo_medio ? `$${linha.custo_medio.toFixed(2)}` : "—"}
                    </td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {linha.nome_na_fonte}
                    </td>
                    <td className={TD}>
                      <a
                        href={linha.url}
                        target="_blank"
                        rel="noreferrer"
                        className="font-[family-name:var(--font-mono)] text-xs underline"
                      >
                        {linha.artefato_sha256.slice(0, 12)}
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        )}
      </Card>

      <Card
        title="Nas suas suites"
        subtitle="Execuções próprias que usaram este modelo. Procedência diferente da de cima: aqui a metodologia é sua."
      >
        {dados.proprios.length === 0 ? (
          <Empty>Este modelo ainda não foi alvo de nenhuma execução sua.</Empty>
        ) : (
          <Scroll>
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>execução</th>
                  <th className={TH}>suite</th>
                  <th className={TH}>alvo</th>
                  <th className={TH}>modelo pedido</th>
                  <th className={TH}>config_hash</th>
                </tr>
              </thead>
              <tbody>
                {dados.proprios.map((linha, i) => (
                  <tr key={i}>
                    <td className={TD}>#{linha.run_id}</td>
                    <td className={TD}>
                      {linha.suite} v{linha.suite_version}
                    </td>
                    <td className={TD}>{linha.alvo}</td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {linha.modelo_pedido}
                    </td>
                    <td
                      className={`${TD} font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]`}
                    >
                      {linha.config_hash.slice(0, 12)}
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
