"use client";

import { useQuery } from "@tanstack/react-query";

import { ApiError, api, keys } from "@/lib/api";

/**
 * Aviso de API fora do ar.
 *
 * O painel é só o front: ele proxia /api/* para o FastAPI. Quando o FastAPI
 * não está no ar, toda tela fica vazia — e tela vazia é indistinguível de
 * "ainda não tem dado". Este aviso torna a diferença explícita e diz o comando
 * exato, em vez de deixar o usuário procurar.
 */
export function ApiStatus() {
  const health = useQuery({
    queryKey: keys.health,
    queryFn: api.health,
    refetchInterval: (query) => (query.state.status === "error" ? 4000 : false),
  });

  const offline = health.isError && (health.error as ApiError)?.offline !== false;
  if (!offline) return null;

  return (
    <div
      role="alert"
      className="mx-auto max-w-[1500px] px-6 pt-6"
    >
      <div
        className="flex flex-wrap items-start gap-3 rounded-r-lg border-l-[3px] px-4 py-3 text-sm"
        style={{
          borderColor: "var(--status-critical)",
          background: "color-mix(in srgb, var(--status-critical) 8%, transparent)",
        }}
      >
        <span aria-hidden>⚠</span>
        <div>
          <strong>A API não está no ar.</strong> O painel é só o front — ele fala com o
          FastAPI em <code className="font-[family-name:var(--font-mono)]">:8787</code>, e
          não há ninguém lá. Nada nesta tela é confiável enquanto isso.
          <div className="mt-2 text-[var(--text-secondary)]">
            Suba os dois juntos:{" "}
            <code className="font-[family-name:var(--font-mono)]">bun run dev</code> — ou,
            num segundo terminal,{" "}
            <code className="font-[family-name:var(--font-mono)]">bun run api</code>.
          </div>
          <div className="mt-1 text-xs text-[var(--text-muted)]">
            Reconectando sozinho a cada 4s.
          </div>
        </div>
      </div>
    </div>
  );
}
