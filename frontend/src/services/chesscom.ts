import { apiFetch } from "@/services/api-client";
import type { ChessComConnection, ChessComConnectionStatus, ChessComProfile } from "@/types/api";

export function getConnection(signal?: AbortSignal) {
  return apiFetch<ChessComConnectionStatus>("/chesscom/account", { signal });
}

export function lookupProfile(username: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ username });
  return apiFetch<ChessComProfile>(`/chesscom/profile?${query}`, { signal });
}

/** Validates the public profile, connects it and starts the full-history import. */
export function connectAccount(username: string) {
  return apiFetch<ChessComConnection>("/chesscom/account", { method: "PUT", json: { username } });
}

export function syncAccount() {
  return apiFetch<ChessComConnection>("/chesscom/account/sync", { method: "POST" });
}

export function disconnectAccount() {
  return apiFetch<void>("/chesscom/account", { method: "DELETE" });
}
