"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Scroll, Tag, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";

const INT = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
const USD = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 4,
});
const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";

function Numero({
  valor,
  rotulo,
  href,
}: {
  valor: string | number;
  rotulo: string;
  href?: string;
}) {
  const conteudo = (
    <>
      <div className="tnum text-2xl font-semibold">{valor}</div>
      <div className="text-xs text-[var(--text-muted)]">{rotulo}</div>
    </>
  );
  return href ? (
    <Link href={href} className="block rounded-lg p-1 hover:underline">
      {conteudo}
    </Link>
  ) : (
    <div className="p-1">{conteudo}</div>
  );
}

export default function Home() {
  const { apiOffline } = useFilters();
  const home = useQuery({ queryKey: keys.home, queryFn: () => api.home() });

  if (apiOffline) return null;
  const dados = home.data;
  if (!dados) {
    return (
      <Card>
        <Empty>{home.isLoading ? "carregando…" : "Sem dados ainda."}</Empty>
      </Card>
    );
  }

  const velhas = dados.fontes.velhas_ou_com_erro;
  const semChave = dados.fontes.sem_credencial;

  return (
    <div className="grid gap-6">
      <Card
        title="Última fotografia"
        subtitle={
          dados.snapshot ? (
            <>
              #{dados.snapshot.id} · {dados.snapshot.status} ·{" "}
              {dados.snapshot.started_at.slice(0, 19)}
            </>
          ) : (
            "nenhuma ainda"
          )
        }
        controls={
          <Link href="/snapshots" className="field text-xs">
            ver fotografias
          </Link>
        }
      >
        {dados.snapshot ? (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Numero
              valor={`${dados.snapshot.fontes_ok}/${dados.snapshot.fontes_total}`}
              rotulo="fontes coletadas"
            />
            <Numero valor={dados.snapshot.fontes_falharam} rotulo="falharam" />
            <Numero valor={dados.snapshot.fontes_puladas} rotulo="puladas" />
            <Numero valor={dados.snapshot.mudancas} rotulo="mudanças detectadas" />
          </div>
        ) : (
          <Empty>
            Nenhuma fotografia. Clique em <strong>ATUALIZAR FOTOGRAFIA</strong> em{" "}
            <Link href="/snapshots" className="underline">
              Fotografias
            </Link>
            .
          </Empty>
        )}

        {velhas.length > 0 ? (
          <div className="mt-4">
            <Warning>
              {velhas.length === 1 ? "Uma fonte está" : `${velhas.length} fontes estão`} velha
              ou com erro: {velhas.map((f) => f.slug).join(", ")}. O dado dela continua na tela —
              com a data em que foi visto, não como se fosse de hoje.
            </Warning>
          </div>
        ) : null}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="O que já está no observatório">
          <div className="grid grid-cols-2 gap-4">
            <Numero
              valor={INT.format(dados.catalogo.modelos_canonicos)}
              rotulo="modelos canônicos"
              href="/modelos"
            />
            <Numero valor={INT.format(dados.catalogo.aliases)} rotulo="nomes conhecidos" />
            <Numero valor={INT.format(dados.catalogo.endpoints)} rotulo="endpoints servidos" />
            <Numero
              valor={INT.format(dados.catalogo.fotografias_de_catalogo)}
              rotulo="fotografias de catálogo"
            />
          </div>
        </Card>

        <Card title="Esperando você">
          <div className="grid grid-cols-2 gap-4">
            <Numero
              valor={dados.filas.identidade}
              rotulo="nomes ambíguos na fila"
              href="/identidade"
            />
            <Numero
              valor={dados.filas.revisao_humana}
              rotulo="respostas para avaliar"
              href="/revisao"
            />
          </div>
          {semChave.length > 0 ? (
            <p className="mt-4 text-xs text-[var(--text-secondary)]">
              Sem credencial:{" "}
              {semChave.map((f) => (
                <span key={f.slug} className="mr-2">
                  <Mono>{f.slug}</Mono> ({f.variavel})
                </span>
              ))}
              <br />
              Elas continuam listadas em{" "}
              <Link href="/fontes" className="underline">
                Fontes
              </Link>{" "}
              — lista que esconde o que falta parece completa.
            </p>
          ) : null}
        </Card>
      </div>

      <Card
        title="O que mudou na última fotografia"
        subtitle="Só severidade alta e média. Preço subindo mais de 20% e modelo que sumiu contam como alta."
      >
        {dados.mudancas.length === 0 ? (
          <Empty>
            Nada relevante mudou. Ou esta é a primeira fotografia, ou as fontes vieram iguais.
          </Empty>
        ) : (
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>severidade</th>
                  <th className={TH}>o quê</th>
                  <th className={TH}>campo</th>
                  <th className={`${TH} text-right`}>antes</th>
                  <th className={`${TH} text-right`}>depois</th>
                  <th className={`${TH} text-right`}>variação</th>
                </tr>
              </thead>
              <tbody>
                {dados.mudancas.map((m, i) => (
                  <tr key={i}>
                    <td className={TD}>
                      <Tag>{m.severidade}</Tag>
                    </td>
                    <td className={`${TD} font-[family-name:var(--font-mono)] text-xs`}>
                      {m.chave}
                    </td>
                    <td className={TD}>{m.campo ?? m.mudanca}</td>
                    <td className={`${TD} text-right text-xs`}>{JSON.stringify(m.antes)}</td>
                    <td className={`${TD} text-right text-xs`}>{JSON.stringify(m.depois)}</td>
                    <td className={`${TD} text-right`}>
                      {m.pct === null ? "—" : `${m.pct > 0 ? "+" : ""}${m.pct.toFixed(0)}%`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        )}
      </Card>

      <Card
        title="Suas execuções"
        subtitle="Gasto real com os modelos avaliados — telemetria da própria chamada, não preço anunciado."
        controls={
          <Link href="/meus-benchmarks" className="field text-xs">
            ver ranking
          </Link>
        }
      >
        <div className="mb-4">
          <Numero valor={USD.format(dados.gasto_total_usd)} rotulo="gasto acumulado" />
        </div>
        {dados.execucoes.length === 0 ? (
          <Empty>
            Nenhuma execução ainda. Rode <Mono>bun run bench:plan</Mono>.
          </Empty>
        ) : (
          <ul className="grid gap-2 text-sm">
            {dados.execucoes.map((run) => (
              <li key={run.id} className="flex flex-wrap items-baseline gap-2">
                <Mono>#{run.id}</Mono>
                <span>{run.suite}</span>
                <Tag>{run.status}</Tag>
                <span className="text-xs text-[var(--text-muted)]">
                  {run.criada_em.slice(0, 19)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
