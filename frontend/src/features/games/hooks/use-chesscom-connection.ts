"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { getConnection } from "@/services/chesscom";
import type { ChessComConnection } from "@/types/api";

export type ConnectionState =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; connection: ChessComConnection | null; disclaimer: string };

const POLL_MS = 2000;

export function isImporting(connection: ChessComConnection | null | undefined): boolean {
  const status = connection?.sync.status;
  return status === "running" || status === "pending";
}

/**
 * The user's Chess.com connection. While an import runs it is polled every
 * two seconds so progress and newly imported games show up live.
 */
export function useChessComConnection() {
  const [state, setState] = useState<ConnectionState>({ status: "loading" });
  const controller = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    try {
      const data = await getConnection(current.signal);
      if (!current.signal.aborted) {
        setState({ status: "ready", connection: data.connection, disclaimer: data.disclaimer });
      }
    } catch {
      if (!current.signal.aborted) setState({ status: "error" });
    }
  }, []);

  useEffect(() => {
    // Initial load; `refresh` only sets state after the request resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
    return () => controller.current?.abort();
  }, [refresh]);

  const importing = state.status === "ready" && isImporting(state.connection);
  useEffect(() => {
    if (!importing) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [importing, refresh]);

  const replace = useCallback((connection: ChessComConnection | null) => {
    setState((current) =>
      current.status === "ready"
        ? { ...current, connection }
        : { status: "ready", connection, disclaimer: connection?.disclaimer ?? "" },
    );
  }, []);

  return { state, refresh, replace };
}
