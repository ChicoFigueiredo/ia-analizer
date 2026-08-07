"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Tag, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";
import type { ItemDaFila } from "@/lib/types";

/**
 * Um caso por vez, com a evidência ao lado.
 *
 * Empilhar a fila inteira convida a aprovar no piloto automático — e um
 * casamento errado de identidade é o defeito mais caro deste produto: ele
 * apresenta comparação inventada com cara de verdade.
 */
function CasoAmbiguo({ item, onDone }: { item: ItemDaFila; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [nota, setNota] = useState("");

  const decidir = useMutation({
    mutationFn: (body: {
      decisao: "aprovar" | "rejeitar" | "adiar";
      release_id?: number | null;
    }) => api.decideIdentity(item.alias_id, { ...body, note: nota || undefined }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["identity-queue"] });
      queryClient.invalidateQueries({ queryKey: ["models"] });
      setNota("");
      onDone();
    },
  });

  const fora = Object.entries(item.fora_da_identidade ?? {});

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Tag>{item.fonte}</Tag>
        {item.temporal ? <Tag>alias temporal</Tag> : null}
        {item.metodo ? <Tag>{item.metodo}</Tag> : null}
      </div>

      <h3 className="text-lg font-semibold break-all">{item.alias}</h3>
      {item.motivo ? (
        <p className="mt-1 text-sm text-[var(--text-secondary)]">{item.motivo}</p>
      ) : null}

      {item.temporal ? (
        <div className="mt-3">
          <Warning>
            <Mono>latest</Mono> aponta para versões diferentes conforme a data. Aprovar aqui
            congela um apontamento móvel como se fosse identidade — só faça isso se você sabe
            para qual versão ele apontava.
          </Warning>
        </div>
      ) : null}

      {fora.length > 0 ? (
        <p className="mt-3 text-xs text-[var(--text-secondary)]">
          O nome carregava, e isto <strong>não</strong> é identidade do modelo:{" "}
          {fora.map(([chave, valor]) => (
            <span key={chave} className="mr-2">
              <Mono>
                {chave}={valor}
              </Mono>
            </span>
          ))}
        </p>
      ) : null}

      <h4 className="eyebrow mt-5">Candidatos</h4>
      {item.candidatos.length === 0 ? (
        <Empty>
          Nenhum modelo conhecido corresponde a este nome. Rejeitar mantém o alias guardado
          sem inventar vínculo.
        </Empty>
      ) : (
        <ul className="mt-2 grid gap-2">
          {item.candidatos.map((cand) => (
            <li
              key={cand.id}
              className="rounded-lg border border-[var(--border)] p-3 text-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-[family-name:var(--font-mono)] text-sm">
                  {cand.chave}
                </span>
                <span className="tnum text-xs text-[var(--text-muted)]">
                  confiança {cand.confianca.toFixed(2)} · {cand.metodo} · {cand.proposto_por}
                </span>
              </div>
              {cand.justificativa ? (
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  {cand.justificativa}
                </p>
              ) : null}
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  className="field cursor-pointer text-xs"
                  disabled={decidir.isPending || cand.release_id === null}
                  onClick={() =>
                    decidir.mutate({ decisao: "aprovar", release_id: cand.release_id })
                  }
                >
                  é este modelo
                </button>
                {cand.release_id !== null ? (
                  <Link
                    href={`/modelo/${cand.release_id}`}
                    className="text-xs text-[var(--text-muted)] underline"
                  >
                    ver perfil
                  </Link>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <input
          className="field min-w-56 flex-1"
          placeholder="por que você decidiu assim (fica no log)"
          value={nota}
          onChange={(e) => setNota(e.target.value)}
        />
        <button
          type="button"
          className="field cursor-pointer"
          disabled={decidir.isPending}
          onClick={() => decidir.mutate({ decisao: "rejeitar" })}
        >
          nenhum destes
        </button>
        <button type="button" className="field cursor-pointer" onClick={onDone}>
          decidir depois
        </button>
      </div>

      {decidir.isError ? (
        <p className="mt-2 text-xs" style={{ color: "var(--status-critical)" }}>
          {(decidir.error as Error).message}
        </p>
      ) : null}
    </Card>
  );
}

export default function IdentidadePage() {
  const { apiOffline } = useFilters();
  const [indice, setIndice] = useState(0);

  const fila = useQuery({
    queryKey: keys.identityQueue("pendente"),
    queryFn: () => api.identityQueue("pendente"),
  });

  if (apiOffline) return null;

  const itens = fila.data?.itens ?? [];
  const contagem = fila.data?.contagem ?? {};
  const atual = itens[indice];

  return (
    <div className="mx-auto grid max-w-4xl gap-4">
      <Card
        title="Identidade dos modelos"
        subtitle={
          <>
            Cada fonte usa um nome diferente para o mesmo modelo. O que a regra resolve
            sozinha já está resolvido; o que sobrou está aqui, porque casar sem evidência é
            como se fabrica comparação errada.
          </>
        }
      >
        <div className="flex flex-wrap gap-4 text-sm">
          {Object.entries(contagem).map(([estado, total]) => (
            <span key={estado} className="tnum">
              <strong>{total}</strong>{" "}
              <span className="text-[var(--text-muted)]">{estado}</span>
            </span>
          ))}
          {Object.keys(contagem).length === 0 ? (
            <Empty>
              Nada resolvido ainda. Rode <Mono>bun run identity:backfill</Mono> depois de{" "}
              <Mono>bun run collect all</Mono>.
            </Empty>
          ) : null}
        </div>
        <p className="mt-3 text-xs text-[var(--text-muted)]">
          <Link href="/modelos" className="underline">
            ver todos os modelos canônicos
          </Link>
        </p>
      </Card>

      {itens.length === 0 ? null : (
        <p className="tnum px-1 text-sm text-[var(--text-secondary)]">
          {atual ? (
            <>
              caso <strong>{indice + 1}</strong> de {itens.length} nesta página da fila
            </>
          ) : (
            <>Página concluída. Recarregue para buscar os próximos pendentes.</>
          )}
        </p>
      )}

      {atual ? (
        <CasoAmbiguo key={atual.alias_id} item={atual} onDone={() => setIndice((i) => i + 1)} />
      ) : null}
    </div>
  );
}
