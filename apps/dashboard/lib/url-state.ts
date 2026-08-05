"use client";

import { useSyncExternalStore } from "react";

/**
 * Estado de filtro guardado na URL.
 *
 * useSyncExternalStore em vez de useState + useEffect: nao ha setState dentro
 * de efeito, nao ha divergencia de hidratacao (o snapshot do servidor e vazio)
 * e o link continua compartilhavel. Tambem dispensa fronteira de Suspense, que
 * useSearchParams exigiria.
 */
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("popstate", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("popstate", listener);
  };
}

function read(key: string): string {
  if (typeof window === "undefined") return "";
  return new URLSearchParams(window.location.search).get(key) ?? "";
}

export function writeParam(key: string, value: string): void {
  const params = new URLSearchParams(window.location.search);
  if (value) params.set(key, value);
  else params.delete(key);
  const query = params.toString();
  window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
  emit();
}

export function useParam(key: string): string {
  return useSyncExternalStore(
    subscribe,
    () => read(key),
    () => "",
  );
}
