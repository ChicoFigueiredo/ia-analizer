"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { use } from "react";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Scroll, Tag } from "@/components/ui";
import { api, keys } from "@/lib/api";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";
const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });

const perMilhao = (v: number | null) => (v === null ? "—" : `$${(v * 1e6).toFixed(2)}`);

function Campo({ rotulo, valor }: { rotulo: string; valor: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-[var(--text-muted)]">{rotulo}</dt>
      <dd className="text-sm">{valor ?? "—"}</dd>
    </div>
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
