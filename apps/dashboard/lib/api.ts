import type {
  AttemptDetail,
  LeaderboardDetalhe,
  LeaderboardResumo,
  HomeResponse,
  ComparacaoResponse,
  CenarioResponse,
  PerfilDeCenario,
  PrecosResponse,
  FontesResponse,
  Mudanca,
  SnapshotDetalhe,
  SnapshotsResponse,
  FilaIdentidade,
  ModelosResponse,
  PerfilModelo,
  AttemptRow,
  BenchmarkDetail,
  BenchmarkRow,
  CatalogResponse,
  CompareResponse,
  MatrixResponse,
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
  home: () => get<HomeResponse>("/api/home"),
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
  fontes: () => get<FontesResponse>("/api/sources"),
  snapshots: () => get<SnapshotsResponse>("/api/snapshots"),
  snapshot: (id: number) => get<SnapshotDetalhe>(`/api/snapshots/${id}`),
  snapshotChanges: (id: number, severity?: string) =>
    get<Mudanca[]>(
      `/api/snapshots/${id}/changes${severity ? `?severity=${encodeURIComponent(severity)}` : ""}`,
    ),
  atualizarFotografia: async (body: { sources?: string[]; endpoints_limit?: number } = {}) => {
    const res = await fetch("/api/snapshots", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ initiated_by: "painel", ...body }),
    });
    if (!res.ok) throw new ApiError((await res.text()).slice(0, 300), { status: res.status });
    return res.json() as Promise<{ ok: boolean; em_andamento: boolean; mensagem: string }>;
  },
  catalog: (params: { source?: string; search?: string; incluidos?: boolean } = {}) => {
    const query = new URLSearchParams();
    if (params.source) query.set("source", params.source);
    if (params.search) query.set("search", params.search);
    if (params.incluidos) query.set("incluidos", "true");
    const suffix = query.toString();
    return get<CatalogResponse>(`/api/catalog${suffix ? `?${suffix}` : ""}`);
  },
  pin: async (body: { source: string; slug: string; state: "fixado" | "oculto" | null }) => {
    const res = await fetch("/api/catalog/pin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new ApiError((await res.text()).slice(0, 300), { status: res.status });
    return res.json() as Promise<{ ok: boolean; state: string | null }>;
  },
  matrix: (runId: number, metric?: string) =>
    get<MatrixResponse>(
      `/api/runs/${runId}/matrix${metric ? `?metric=${encodeURIComponent(metric)}` : ""}`,
    ),
  compareModels: (releases: number[], soComuns = false) =>
    get<ComparacaoResponse>(
      `/api/compare/models?releases=${releases.join(",")}&so_comuns=${soComuns}`,
    ),
  compare: (slugs: string[]) =>
    get<CompareResponse>(`/api/compare?slugs=${encodeURIComponent(slugs.join(","))}`),
  priceChanges: () => get<PriceChangeRow[]>("/api/catalog/prices"),
  benchmarks: () => get<BenchmarkRow[]>("/api/benchmarks"),
  benchmark: (slug: string, metric: string) =>
    get<BenchmarkDetail>(`/api/benchmarks/${slug}?metric=${encodeURIComponent(metric)}`),
  leaderboards: () => get<LeaderboardResumo[]>("/api/leaderboards"),
  // `leaderboard` (singular) ja e o ranking de UMA execucao propria; este e o
  // quadro declarado em YAML, que e outra coisa.
  quadro: (slug: string) =>
    get<LeaderboardDetalhe>(`/api/leaderboards/${encodeURIComponent(slug)}`),
  models: (search?: string) =>
    get<ModelosResponse>(`/api/models${search ? `?search=${encodeURIComponent(search)}` : ""}`),
  model: (id: number) => get<PerfilModelo>(`/api/models/${id}`),
  prices: (id: number) => get<PrecosResponse>(`/api/models/${id}/prices`),
  scenarioProfiles: () => get<PerfilDeCenario[]>("/api/scenarios"),
  scenarioCost: async (body: { perfil: string; releases: number[] }) => {
    const res = await fetch("/api/scenarios/cost", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new ApiError((await res.text()).slice(0, 300), { status: res.status });
    return res.json() as Promise<CenarioResponse>;
  },
  identityQueue: (status = "pendente") =>
    get<FilaIdentidade>(`/api/identity/review?status=${encodeURIComponent(status)}&limit=50`),
  decideIdentity: async (
    aliasId: number,
    body: { decisao: "aprovar" | "rejeitar" | "adiar"; release_id?: number | null; note?: string },
  ) => {
    const res = await fetch(`/api/identity/review/${aliasId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new ApiError((await res.text()).slice(0, 300), { status: res.status });
    return res.json() as Promise<{ ok: boolean; review_status: string }>;
  },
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
  home: ["home"] as const,
  runs: ["runs"] as const,
  profiles: ["profiles"] as const,
  leaderboard: (runId: number, profile: string) => ["leaderboard", runId, profile] as const,
  attempts: (runId: number) => ["attempts", runId] as const,
  attempt: (id: number) => ["attempt", id] as const,
  review: (runId: number) => ["review", runId] as const,
  sources: ["sources"] as const,
  catalog: (source: string, search: string, incluidos: boolean) =>
    ["catalog", source, search, incluidos] as const,
  matrix: (runId: number, metric: string) => ["matrix", runId, metric] as const,
  compare: (slugs: string[]) => ["compare", slugs.join(",")] as const,
  compareModels: (releases: number[], soComuns: boolean) =>
    ["compare-models", releases.join(","), soComuns] as const,
  priceChanges: ["price-changes"] as const,
  benchmarks: ["benchmarks"] as const,
  benchmark: (slug: string, metric: string) => ["benchmark", slug, metric] as const,
  models: (search: string) => ["models", search] as const,
  leaderboards: ["leaderboards"] as const,
  quadro: (slug: string) => ["quadro", slug] as const,
  model: (id: number) => ["model", id] as const,
  identityQueue: (status: string) => ["identity-queue", status] as const,
  fontes: ["fontes"] as const,
  snapshots: ["snapshots"] as const,
  snapshot: (id: number) => ["snapshot", id] as const,
  snapshotChanges: (id: number, severity: string) => ["snapshot-changes", id, severity] as const,
  prices: (id: number) => ["prices", id] as const,
  scenarioProfiles: ["scenario-profiles"] as const,
  scenarioCost: (perfil: string, releases: number[]) =>
    ["scenario-cost", perfil, releases.join(",")] as const,
};
