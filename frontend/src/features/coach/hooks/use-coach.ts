"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/services/api-client";
import {
  askCoach,
  createCoachSession,
  deleteCoachSession,
  getCoachSession,
  getCoachStatus,
  listCoachSessions,
} from "@/services/coach";
import type { CoachIntent, CoachMessage, CoachSession, CoachStatus } from "@/types/api";

export interface PendingQuestion {
  content: string;
  ply: number;
}

export function coachErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429 && error.retryAfter) {
      return `${error.detail ?? "Too many questions."} Try again in ${error.retryAfter}s.`;
    }
    return error.detail ?? "The coach couldn't answer. Please try again.";
  }
  return "Can't reach Chessway right now. Check your connection and try again.";
}

/**
 * Conversations of one game: the list, the open conversation and sending questions.
 * A conversation is created with its first question (no empty ones are left behind), and
 * a failed question leaves the stored conversation untouched: the caller keeps the text.
 * Mount with `key={gameId}`.
 */
export function useCoach(gameId: string) {
  const [status, setStatus] = useState<CoachStatus | null>(null);
  const [sessions, setSessions] = useState<CoachSession[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<CoachMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState<PendingQuestion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);

  const open = useCallback(async (sessionId: string, signal?: AbortSignal) => {
    const detail = await getCoachSession(sessionId, signal);
    if (!alive.current || signal?.aborted) return;
    setActiveId(detail.id);
    setMessages(detail.messages);
  }, []);

  useEffect(() => {
    alive.current = true;
    const controller = new AbortController();
    Promise.all([getCoachStatus(controller.signal), listCoachSessions(gameId, controller.signal)])
      .then(async ([coachStatus, list]) => {
        if (controller.signal.aborted) return;
        setStatus(coachStatus);
        setSessions(list);
        if (list[0]) await open(list[0].id, controller.signal);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Couldn't load your coaching history.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      alive.current = false;
      controller.abort();
    };
  }, [gameId, open]);

  const select = useCallback(
    async (sessionId: string) => {
      setError(null);
      try {
        await open(sessionId);
      } catch (cause) {
        setError(coachErrorMessage(cause));
      }
    },
    [open],
  );

  const startNew = useCallback(() => {
    setActiveId(null);
    setMessages([]);
    setError(null);
  }, []);

  /** Resolves true when the question was answered and stored. */
  const ask = useCallback(
    async (content: string, ply: number, intent?: CoachIntent): Promise<boolean> => {
      setError(null);
      setPending({ content, ply });
      try {
        const sessionId = activeId ?? (await createCoachSession(gameId)).id;
        const answer = await askCoach(sessionId, { content, ply, intent });
        if (!alive.current) return true;
        setActiveId(sessionId);
        setMessages((current) => [...current, answer.user_message, answer.assistant_message]);
        setSessions((current) => [
          answer.session,
          ...current.filter((session) => session.id !== answer.session.id),
        ]);
        return true;
      } catch (cause) {
        if (alive.current) setError(coachErrorMessage(cause));
        return false;
      } finally {
        if (alive.current) setPending(null);
      }
    },
    [activeId, gameId],
  );

  const remove = useCallback(
    async (sessionId: string) => {
      try {
        await deleteCoachSession(sessionId);
      } catch (cause) {
        setError(coachErrorMessage(cause));
        return;
      }
      setSessions((current) => current.filter((session) => session.id !== sessionId));
      if (sessionId === activeId) {
        setActiveId(null);
        setMessages([]);
      }
    },
    [activeId],
  );

  return {
    status,
    sessions,
    activeId,
    messages,
    loading,
    pending,
    error,
    select,
    startNew,
    ask,
    remove,
  };
}
