import type {
  AttemptDetail,
  AttemptRow,
  Health,
  Leaderboard,
  Profile,
  ReviewTask,
  RunSummary,
} from "./types";

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  if (!res.ok) {
    throw new Error(`${res.status} ${res.statusText}: ${(await res.text()).slice(0, 300)}`);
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
};
