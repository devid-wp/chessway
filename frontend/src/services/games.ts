import { apiFetch } from "@/services/api-client";
import type {
  AnalysisState,
  GameAnalysis,
  GameDetail,
  GameOutcome,
  GamePage,
  TimeClass,
} from "@/types/api";

export interface GameQuery {
  result?: GameOutcome;
  timeClass?: TimeClass;
  q?: string;
  page?: number;
  pageSize?: number;
}

export function listGames(query: GameQuery, signal?: AbortSignal) {
  const params = new URLSearchParams();
  if (query.result) params.set("result", query.result);
  if (query.timeClass) params.set("time_class", query.timeClass);
  if (query.q?.trim()) params.set("q", query.q.trim());
  if (query.page && query.page > 1) params.set("page", String(query.page));
  if (query.pageSize) params.set("page_size", String(query.pageSize));
  const suffix = params.size ? `?${params}` : "";
  return apiFetch<GamePage>(`/games${suffix}`, { signal });
}

export function getGame(id: string, signal?: AbortSignal) {
  return apiFetch<GameDetail>(`/games/${encodeURIComponent(id)}`, { signal });
}

export function getAnalysis(id: string, signal?: AbortSignal) {
  return apiFetch<AnalysisState>(`/games/${encodeURIComponent(id)}/analysis`, { signal });
}

export function startAnalysis(id: string, depth?: number) {
  return apiFetch<GameAnalysis>(`/games/${encodeURIComponent(id)}/analysis`, {
    method: "POST",
    json: depth ? { depth } : {},
  });
}
