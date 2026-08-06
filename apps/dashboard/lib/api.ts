import type {
  AttemptDetail,
  AttemptRow,
  BenchmarkDetail,
  BenchmarkRow,
  CatalogResponse,
  Health,
  Leaderboard,
  PriceChangeRow,
  Profile,
  ReviewTask,
  RunSummary,
  SourcesResponse,
} from "./types";

/**
 * Erro de API que sabe distinguir "a API respondeu não" de "a API não está no ar".
 *
 * Sem essa distinção o painel mostrava "nenhuma execução ainda" quando o
 * FastAPI estava desligado — uma mensagem falsa que manda o usuário rodar um
 * benchmark quando o que falta é subir a API.
 */
export class ApiError extends Error {
  readonly offline: boolean;
  readonly status: number | null;

  constructor(message: string, { offline = false, status = null as number | null } = {}) {
    super(message);
    this.name = "ApiError";
    this.offline = offline;
    this.status = status;
  }
}

async function get<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { headers: { Accept: "application/json" } });
  } catch {
    throw new ApiError(`não consegui falar com a API em ${path}`, { offline: true });
  }
  if (!res.ok) {
    // 5xx aqui quase sempre é o rewrite do Next falhando em alcançar o
    // FastAPI (ECONNREFUSED), não um erro de aplicação.
    throw new ApiError(`${res.status} ${res.statusText}: ${(await res.text()).slice(0, 300)}`, {
      offline: res.status >= 500,
      status: res.status,
    });
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => get<Health>("/api/health"),
  runs: () => get<RunSummary[]>("/api/runs"),
  profiles: () => get<Profile[]>("/api/profiles"),
  leaderboard: (runId: number, profile?: string) =>
    get<Leaderboard>(
      `/api/runs/${runId}/leaderboard${profile ? `?profile=${encodeURIComponent(profile)}` : ""}`,
    ),
  attempts: (runId: number) => get<AttemptRow[]>(`/api/runs/${runId}/attempts`),
  attempt: (attemptId: number) => get<AttemptDetail>(`/api/attempts/${attemptId}`),
  review: (runId: number) => get<ReviewTask[]>(`/api/runs/${runId}/review`),
  sources: () => get<SourcesResponse>("/api/sources"),
  catalog: (params: { source?: string; search?: string } = {}) => {
    const query = new URLSearchParams();
    if (params.source) query.set("source", params.source);
    if (params.search) query.set("search", params.search);
    const suffix = query.toString();
    return get<CatalogResponse>(`/api/catalog${suffix ? `?${suffix}` : ""}`);
  },
  priceChanges: () => get<PriceChangeRow[]>("/api/catalog/prices"),
  benchmarks: () => get<BenchmarkRow[]>("/api/benchmarks"),
  benchmark: (slug: string, metric: string) =>
    get<BenchmarkDetail>(`/api/benchmarks/${slug}?metric=${encodeURIComponent(metric)}`),
  submitReview: async (taskId: number, body: { score: number; justification?: string | null }) => {
    const res = await fetch(`/api/review/${taskId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error((await res.text()).slice(0, 300));
    return res.json() as Promise<{ ok: boolean; measurement_id: number }>;
  },
};

export const keys = {
  health: ["health"] as const,
  runs: ["runs"] as const,
  profiles: ["profiles"] as const,
  leaderboard: (runId: number, profile: string) => ["leaderboard", runId, profile] as const,
  attempts: (runId: number) => ["attempts", runId] as const,
  attempt: (id: number) => ["attempt", id] as const,
  review: (runId: number) => ["review", runId] as const,
  sources: ["sources"] as const,
  catalog: (source: string, search: string) => ["catalog", source, search] as const,
  priceChanges: ["price-changes"] as const,
  benchmarks: ["benchmarks"] as const,
  benchmark: (slug: string, metric: string) => ["benchmark", slug, metric] as const,
};
