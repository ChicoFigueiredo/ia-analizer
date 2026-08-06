"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useFilters } from "@/app/providers";
import { Card, Empty, Mono, Tag } from "@/components/ui";
import { api, keys } from "@/lib/api";
import { caseText } from "@/lib/format";
import type { ReviewTask } from "@/lib/types";

/**
 * Um item por vez, de proposito.
 *
 * Empilhar a fila inteira numa pagina convida a comparar respostas entre si e
 * a pontuar no piloto automatico. A rubrica pede julgamento absoluto de cada
 * resposta, entao a tela mostra uma so - e nunca o nome do modelo.
 */
function ReviewOne({
  task,
  runId,
  onDone,
}: {
  task: ReviewTask;
  runId: number;
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const [score, setScore] = useState("");
  const [justification, setJustification] = useState("");

  const submit = useMutation({
    mutationFn: () =>
      api.submitReview(task.task_id, {
        score: Number(score.replace(",", ".")),
        justification: justification || null,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: keys.review(runId) });
      queryClient.invalidateQueries({ queryKey: ["leaderboard"] });
      setScore("");
      setJustification("");
      onDone();
    },
  });

  const scale = task.scale;
  const steps = scale
    ? Array.from({ length: Math.round(scale.max - scale.min) + 1 }, (_, i) => scale.min + i)
    : [];

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Tag>{task.metric}</Tag>
        <Mono>caso {task.case}</Mono>
      </div>

      <h3 className="eyebrow">Entrada apresentada</h3>
      <pre className="mt-1 max-h-44 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--page)] p-3 text-xs whitespace-pre-wrap">
        {caseText(task.case_payload)}
      </pre>

      <h3 className="eyebrow mt-4">Resposta — autor oculto</h3>
      <pre className="mt-1 max-h-[46vh] overflow-auto rounded-lg border border-[var(--border)] bg-[var(--page)] p-3 text-sm whitespace-pre-wrap">
        {task.response_text ?? ""}
      </pre>

      {task.rubric ? (
        <details className="mt-3">
          <summary className="cursor-pointer text-xs text-[var(--text-muted)]">
            ver rubrica
          </summary>
          <pre className="mt-1 max-h-72 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--page)] p-3 text-xs whitespace-pre-wrap">
            {task.rubric}
          </pre>
        </details>
      ) : null}

      <div className="mt-5 flex flex-wrap items-center gap-3">
        {steps.length > 0 && steps.length <= 11 ? (
          <div className="flex gap-1" role="radiogroup" aria-label="nota">
            {steps.map((step) => {
              const selected = score === String(step);
              return (
                <button
                  key={step}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  onClick={() => setScore(String(step))}
                  className="field tnum w-11 cursor-pointer text-center"
                  style={
                    selected
                      ? {
                          borderColor: "var(--series-1)",
                          color: "var(--series-1)",
                          background: "color-mix(in srgb, var(--series-1) 10%, transparent)",
                        }
                      : undefined
                  }
                >
                  {step}
                </button>
              );
            })}
          </div>
        ) : (
          <input
            type="number"
            step="0.5"
            min={scale?.min}
            max={scale?.max}
            value={score}
            onChange={(e) => setScore(e.target.value)}
            placeholder={scale ? `${scale.min}–${scale.max}` : "nota"}
            className="field w-28"
          />
        )}

        <input
          type="text"
          value={justification}
          onChange={(e) => setJustification(e.target.value)}
          placeholder="justificativa (opcional)"
          className="field min-w-56 flex-1"
        />
        <button
          type="button"
          className="field cursor-pointer"
          onClick={() => submit.mutate()}
          disabled={score === "" || submit.isPending}
        >
          {submit.isPending ? "gravando…" : "gravar e avançar"}
        </button>
        <button type="button" className="field cursor-pointer" onClick={onDone}>
          pular
        </button>
      </div>

      {submit.isError ? (
        <p className="mt-2 text-xs" style={{ color: "var(--status-critical)" }}>
          {(submit.error as Error).message}
        </p>
      ) : null}
    </Card>
  );
}

export default function ReviewPage() {
  const { runId, apiOffline } = useFilters();
  const [index, setIndex] = useState(0);

  const queue = useQuery({
    queryKey: keys.review(runId ?? 0),
    queryFn: () => api.review(runId as number),
    enabled: runId !== null,
  });

  if (runId === null) {
    if (apiOffline) return null;
    return (
      <Card>
        <Empty>Nenhuma execução selecionada.</Empty>
      </Card>
    );
  }

  const tasks = queue.data ?? [];
  const current = tasks[index];

  return (
    <div className="mx-auto grid max-w-4xl gap-4">
      <Card
        title="Fila de revisão humana"
        subtitle="Avaliação às cegas: o nome do modelo não aparece, de propósito. Saber quem respondeu contamina a nota."
      >
        {tasks.length === 0 ? (
          <Empty>
            Fila vazia. Métricas do tipo <Mono>human</Mono> entram aqui quando você roda{" "}
            <Mono>bun run bench:measure {runId}</Mono>.
          </Empty>
        ) : (
          <p className="tnum text-sm text-[var(--text-secondary)]">
            {current ? (
              <>
                item <strong>{index + 1}</strong> de {tasks.length} nesta página da fila
              </>
            ) : (
              <>
                Página concluída. Recarregue para buscar os próximos itens pendentes.
              </>
            )}
          </p>
        )}
      </Card>

      {current ? (
        <ReviewOne
          key={current.task_id}
          task={current}
          runId={runId}
          onDone={() => setIndex((i) => i + 1)}
        />
      ) : null}
    </div>
  );
}
