import { apiFetch } from "@/services/api-client";
import type {
  CoachAnswer,
  CoachIntent,
  CoachSession,
  CoachSessionDetail,
  CoachStatus,
  MoveInsights,
} from "@/types/api";

const id = encodeURIComponent;

export const getCoachStatus = (signal?: AbortSignal) =>
  apiFetch<CoachStatus>("/coach/status", { signal });

export const listCoachSessions = (gameId: string, signal?: AbortSignal) =>
  apiFetch<CoachSession[]>(`/coach/games/${id(gameId)}/sessions`, { signal });

export const createCoachSession = (gameId: string) =>
  apiFetch<CoachSession>(`/coach/games/${id(gameId)}/sessions`, { method: "POST", json: {} });

export const getCoachSession = (sessionId: string, signal?: AbortSignal) =>
  apiFetch<CoachSessionDetail>(`/coach/sessions/${id(sessionId)}`, { signal });

export const deleteCoachSession = (sessionId: string) =>
  apiFetch<void>(`/coach/sessions/${id(sessionId)}`, { method: "DELETE" });

export const askCoach = (
  sessionId: string,
  question: { content: string; ply: number; intent?: CoachIntent },
) =>
  apiFetch<CoachAnswer>(`/coach/sessions/${id(sessionId)}/messages`, {
    method: "POST",
    json: question,
  });

export const getMoveInsights = (signal?: AbortSignal) =>
  apiFetch<MoveInsights>("/insights/moves", { signal });
