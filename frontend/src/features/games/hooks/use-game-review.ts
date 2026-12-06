"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/services/api-client";
import { getAnalysis, getGame, startAnalysis } from "@/services/games";
import type { AnalysisState, GameDetail } from "@/types/api";

export type GameLoad =
  | { status: "loading" }
  | { status: "not-found" }
  | { status: "error" }
  | { status: "ready"; game: GameDetail };

const POLL_MS = 1500;

const running = (state: AnalysisState | null) =>
  state?.analysis?.status === "pending" || state?.analysis?.status === "running";

/**
 * Loads one imported game and its stored analysis; polls while Stockfish is working.
 * Mount it with `key={id}` so navigating to another game starts from a clean state.
 */
export function useGameReview(id: string) {
  const [load, setLoad] = useState<GameLoad>({ status: "loading" });
  const [analysis, setAnalysis] = useState<AnalysisState | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const stopped = useRef(false);

  useEffect(() => {
    stopped.current = false;
    const controller = new AbortController();
    Promise.all([getGame(id, controller.signal), getAnalysis(id, controller.signal)])
      .then(([game, state]) => {
        setLoad({ status: "ready", game });
        setAnalysis(state);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setLoad({
          status: error instanceof ApiError && error.status === 404 ? "not-found" : "error",
        });
      });
    return () => {
      stopped.current = true;
      controller.abort();
    };
  }, [id]);

  const polling = running(analysis);
  useEffect(() => {
    if (!polling) return;
    const timer = window.setInterval(() => {
      getAnalysis(id)
        .then((state) => {
          if (!stopped.current) setAnalysis(state);
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [polling, id]);

  const analyse = useCallback(
    async (depth?: number) => {
      setStarting(true);
      setAnalysisError(null);
      try {
        const started = await startAnalysis(id, depth);
        setAnalysis((current) => ({
          engine: current?.engine ?? {
            available: true,
            default_depth: 16,
            min_depth: 8,
            max_depth: 24,
          },
          analysis: started,
        }));
      } catch (error) {
        setAnalysisError(
          error instanceof ApiError
            ? (error.detail ?? "The analysis could not be started.")
            : "Can't reach Chessway right now.",
        );
      } finally {
        setStarting(false);
      }
    },
    [id],
  );

  return { load, analysis, analysisError, starting, analyse };
}
