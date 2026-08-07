"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Scroll, Tag, Warning } from "@/components/ui";
import { api, keys } from "@/lib/api";
import type { SnapshotFonte, SnapshotResumo } from "@/lib/types";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";

/** Estado sempre com ícone + rótulo: cor sozinha não é informação acessível. */
const ESTADO: Record<string, { icone: string; cor: string }> = {
  completed: { icone: "✓", cor: "var(--status-good)" },
  ok: { icone: "✓", cor: "var(--status-good)" },
  partial: { icone: "◐", cor: "var(--status-warning)" },
  skipped: { icone: "–", cor: "var(--text-muted)" },
  failed: { icone: "✕", cor: "var(--status-critical)" },
  running: { icone: "…", cor: "var(--text-secondary)" },
  queued: { icone: "·", cor: "var(--text-muted)" },
};

const COR_SEVERIDADE: Record<string, string> = {
  alta: "var(--status-critical)",
  media: "var(--status-warning)",
  info: "var(--text-muted)",
};

function Estado({ valor }: { valor: string }) {
  const { icone, cor } = ESTADO[valor] ?? { icone: "·", cor: "var(--text-primary)" };
  return (
    <span className="inline-flex items-center gap-1 text-sm" style={{ color: cor }}>
      <span aria-hidden>{icone}</span>
      {valor}
    </span>
  );
}

function LinhaDeFonte({ fonte }: { fonte: SnapshotFonte }) {
  return (
    <tr>
      <td className={TD}>
        <Mono>{fonte.fonte}</Mono>
      </td>
      <td className={TD}>
        <Estado valor={fonte.status} />
      </td>
      <td className={`${TD} tnum text-right`}>{fonte.registros || "—"}</td>
      <td className={TD}>{fonte.mudou ? "sim" : "não"}</td>
      <td className={`${TD} text-xs`}>
        {fonte.erro ?? (fonte.avisos.length ? fonte.avisos.join(" · ") : "—")}
      </td>
    </tr>
  );
}

export default function SnapshotsPage() {
  const { apiOffline } = useFilters();
  const queryClient = useQueryClient();
  const [selecionada, setSelecionada] = useState<number | null>(null);
  const [severidade, setSeveridade] = useState<string>("");

  const lista = useQuery({
    queryKey: keys.snapshots,
    queryFn: () => api.snapshots(),
    // Enquanto a coleta roda, o painel acompanha. Parada a coleta, para de bater.
    refetchInterval: (query) => (query.state.data?.em_andamento ? 2000 : false),
  });

  const emAndamento = lista.data?.em_andamento ?? false;
  const snapshots: SnapshotResumo[] = lista.data?.snapshots ?? [];
  const atualId = selecionada ?? snapshots[0]?.id ?? null;

  const detalhe = useQuery({
    queryKey: keys.snapshot(atualId ?? 0),
    queryFn: () => api.snapshot(atualId as number),
    enabled: atualId !== null,
    refetchInterval: emAndamento ? 2000 : false,
  });

  const mudancas = useQuery({
    queryKey: keys.snapshotChanges(atualId ?? 0, severidade),
    queryFn: () => api.snapshotChanges(atualId as number, severidade || undefined),
    enabled: atualId !== null,
  });

  const atualizar = useMutation({
    mutationFn: () => api.atualizarFotografia({}),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: keys.snapshots });
      setSelecionada(null);
    },
  });

  if (apiOffline) return null;

  return (
    <div className="grid gap-6">
      <Card
        title="Fotografias do mercado"
        subtitle={
          <>
            Cada fotografia coleta todas as fontes habilitadas, guarda o payload bruto com
            sha256 e compara com a anterior. Uma fonte que falha <strong>não</strong> apaga o
            que ela já tinha trazido — a fotografia vira parcial e o dado antigo continua
            valendo, com a data em que foi visto.
          </>
        }
        controls={
          <button
            type="button"
            className="field cursor-pointer font-semibold"
            onClick={() => atualizar.mutate()}
            disabled={emAndamento || atualizar.isPending}
          >
            {emAndamento ? "coletando…" : "ATUALIZAR FOTOGRAFIA"}
          </button>
        }
      >
        {atualizar.isError ? (
          <Warning>{(atualizar.error as Error).message}</Warning>
        ) : null}
        {snapshots.length === 0 ? (
          <Empty>
            Nenhuma fotografia ainda. Clique no botão acima ou rode{" "}
            <Mono>bun run snapshot:create</Mono>.
          </Empty>
        ) : (
          <Scroll>
            <table className="tnum w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>#</th>
                  <th className={TH}>status</th>
                  <th className={`${TH} text-right`}>fontes ok</th>
                  <th className={`${TH} text-right`}>falharam</th>
                  <th className={`${TH} text-right`}>puladas</th>
                  <th className={`${TH} text-right`}>mudanças</th>
                  <th className={TH}>iniciada por</th>
                  <th className={TH}>quando</th>
                </tr>
              </thead>
              <tbody>
                {snapshots.map((s) => (
                  <tr
                    key={s.id}
                    onClick={() => setSelecionada(s.id)}
                    className="cursor-pointer"
                    style={
                      s.id === atualId
                        ? { background: "color-mix(in srgb, var(--series-1) 8%, transparent)" }
                        : undefined
                    }
                  >
                    <td className={TD}>{s.id}</td>
                    <td className={TD}>
                      <Estado valor={s.status} />
                    </td>
                    <td className={`${TD} text-right`}>
                      {s.fontes_ok}/{s.fontes_total}
                    </td>
                    <td className={`${TD} text-right`}>{s.fontes_falharam || "—"}</td>
                    <td className={`${TD} text-right`}>{s.fontes_puladas || "—"}</td>
                    <td className={`${TD} text-right`}>{s.mudancas || "—"}</td>
                    <td className={TD}>{s.iniciado_por}</td>
                    <td className={`${TD} text-xs`}>{s.started_at.slice(0, 19)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
        )}
      </Card>

      {detalhe.data ? (
        <Card
          title={`Fotografia ${detalhe.data.id}`}
          subtitle={
            <>
              {detalhe.data.artefatos} artefatos <strong>novos</strong> guardados com sha256
              (conteúdo idêntico não vira artefato novo) ·{" "}
              {detalhe.data.published_at
                ? `publicada em ${detalhe.data.published_at.slice(0, 19)}`
                : "não publicada"}
            </>
          }
        >
          <Scroll>
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th className={TH}>fonte</th>
                  <th className={TH}>status</th>
                  <th className={`${TH} text-right`}>registros</th>
                  <th className={TH}>trouxe novidade</th>
                  <th className={TH}>motivo / aviso</th>
                </tr>
              </thead>
              <tbody>
                {detalhe.data.fontes.map((f) => (
                  <LinhaDeFonte key={f.fonte} fonte={f} />
                ))}
              </tbody>
            </table>
          </Scroll>
        </Card>
      ) : null}

      {atualId !== null ? (
        <Card
          title="O que mudou"
          subtitle="Comparação com a fotografia anterior. Fonte que não trouxe payload novo fica de fora — não coletar de novo não é sumir."
          controls={
            <select
              className="field text-xs"
              value={severidade}
              onChange={(e) => setSeveridade(e.target.value)}
              aria-label="filtrar por severidade"
            >
              <option value="">todas as severidades</option>
              <option value="alta">alta</option>
              <option value="media">média</option>
              <option value="info">info</option>
            </select>
          }
        >
          {(mudancas.data ?? []).length === 0 ? (
            <Empty>
              Nenhuma mudança registrada. Ou nada mudou desde a fotografia anterior, ou esta é
              a primeira.
            </Empty>
          ) : (
            <Scroll>
              <table className="tnum w-full text-sm">
                <thead>
                  <tr>
                    <th className={TH}>severidade</th>
                    <th className={TH}>tipo</th>
                    <th className={TH}>o quê</th>
                    <th className={TH}>campo</th>
                    <th className={`${TH} text-right`}>antes</th>
                    <th className={`${TH} text-right`}>depois</th>
                    <th className={`${TH} text-right`}>variação</th>
                  </tr>
                </thead>
                <tbody>
                  {(mudancas.data ?? []).map((m) => (
                    <tr key={m.id}>
                      <td className={TD}>
                        <span
                          className="inline-flex items-center gap-1 text-xs"
                          style={{ color: COR_SEVERIDADE[m.severidade] }}
                        >
                          <span aria-hidden>
                            {m.severidade === "alta" ? "▲" : m.severidade === "media" ? "◆" : "·"}
                          </span>
                          {m.severidade}
                        </span>
                      </td>
                      <td className={TD}>
                        <Tag>{m.tipo}</Tag>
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
      ) : null}
    </div>
  );
}
