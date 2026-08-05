"use client";

import { useQuery } from "@tanstack/react-query";

import { api, keys } from "@/lib/api";
import { caseText, money, num, seconds, shortHash } from "@/lib/format";
import { Card, Empty, Mono, Scroll, Tag } from "./ui";

const TH = "px-3 py-2 text-left text-xs font-semibold text-[var(--text-muted)]";
const TD = "px-3 py-2 border-t border-[var(--border)] align-top";

function Pre({ children }: { children: React.ReactNode }) {
  return (
    <pre className="mt-1 max-h-72 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--page)] p-3 text-xs whitespace-pre-wrap">
      {children}
    </pre>
  );
}

export function AttemptDetailPanel({ attemptId }: { attemptId: number }) {
  const detail = useQuery({
    queryKey: keys.attempt(attemptId),
    queryFn: () => api.attempt(attemptId),
  });

  if (!detail.data) {
    return (
      <Card title="Detalhe">
        <Empty>Carregando…</Empty>
      </Card>
    );
  }

  const d = detail.data;
  const t = d.telemetry;

  return (
    <Card
      title={`Execução #${d.id} · ${d.target}`}
      subtitle={
        <>
          pedido <Mono>{d.config.model ?? "?"}</Mono> · servido{" "}
          <Mono>{d.model_served ?? "?"}</Mono>
          {d.provider ? <> · {d.provider}</> : null}
        </>
      }
    >
      <div className="tnum mb-4 flex flex-wrap gap-3 text-xs text-[var(--text-muted)]">
        <span>{money(t.cost_usd)}</span>
        <span>{seconds(t.latency_ms)}</span>
        {t.ttft_ms ? <span>TTFT {seconds(t.ttft_ms)}</span> : null}
        <span>in {t.input_tokens ?? "—"}</span>
        <span>out {t.output_tokens ?? "—"}</span>
        {t.reasoning_tokens ? <span>reasoning {t.reasoning_tokens}</span> : null}
        <span>retries {t.retries}</span>
        {t.finish_reason ? <span>{t.finish_reason}</span> : null}
      </div>

      <h3 className="eyebrow">Caso</h3>
      <Pre>{caseText(d.case_payload)}</Pre>

      <h3 className="eyebrow mt-4">Resposta</h3>
      <Pre>{d.response_text ?? ""}</Pre>

      {d.reasoning_text ? (
        <details className="mt-3">
          <summary className="cursor-pointer text-xs text-[var(--text-muted)]">
            raciocínio exposto pelo modelo
          </summary>
          <Pre>{d.reasoning_text}</Pre>
        </details>
      ) : null}

      <h3 className="eyebrow mt-4">Notas</h3>
      {d.measurements.length === 0 ? (
        <Empty>
          Sem medições. Rode <Mono>bun run bench:measure {d.run_id}</Mono>.
        </Empty>
      ) : (
        <Scroll>
          <table className="w-full text-sm">
            <thead>
              <tr>
                <th className={TH}>métrica</th>
                <th className={TH}>tipo</th>
                <th className={`${TH} text-right`}>valor</th>
                <th className={TH}>quem mediu</th>
                <th className={TH}>justificativa / erro</th>
                <th className={TH}>metodologia</th>
              </tr>
            </thead>
            <tbody>
              {d.measurements.map((m, i) => (
                <tr key={i}>
                  <td className={TD}>{m.metric}</td>
                  <td className={TD}>
                    <Tag>{m.type}</Tag>
                  </td>
                  <td className={`${TD} tnum text-right`}>
                    {m.value === null ? (m.error ? "erro" : "—") : num(m.value)}
                  </td>
                  <td className={`${TD} font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]`}>
                    {m.ref}
                  </td>
                  <td className={`${TD} max-w-72 text-xs text-[var(--text-secondary)]`}>
                    <span className="line-clamp-3 whitespace-normal">
                      {m.justification || m.error || ""}
                    </span>
                  </td>
                  <td className={`${TD} font-[family-name:var(--font-mono)] text-xs text-[var(--text-muted)]`}>
                    {m.methodology_sha256 ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroll>
      )}

      <h3 className="eyebrow mt-4">Procedência</h3>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
        <dt className="text-[var(--text-secondary)]">config_hash</dt>
        <dd>
          <Mono>{d.config_hash}</Mono>
        </dd>
        <dt className="text-[var(--text-secondary)]">request_id</dt>
        <dd>
          <Mono>{d.request_id ?? "—"}</Mono>
        </dd>
        <dt className="text-[var(--text-secondary)]">sha256 da resposta</dt>
        <dd>
          <Mono>{shortHash(d.response_sha256, 24)}</Mono>
        </dd>
        <dt className="text-[var(--text-secondary)]">artefato bruto</dt>
        <dd>
          <Mono>{d.artifact_path ?? "—"}</Mono>
        </dd>
      </dl>
    </Card>
  );
}
