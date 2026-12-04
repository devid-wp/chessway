"use client";

import { useMemo, useSyncExternalStore } from "react";

import { deserializeGame, SAVED_GAME_KEY } from "../lib/saved-game";

const listeners = new Set<() => void>();
const notify = () => listeners.forEach((listener) => listener());

function readRaw(): string | null {
  try {
    return window.localStorage.getItem(SAVED_GAME_KEY);
  } catch {
    return null;
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

export function writeSavedGame(raw: string) {
  try {
    window.localStorage.setItem(SAVED_GAME_KEY, raw);
  } catch {
    // Storage unavailable: the game simply won't survive a reload.
  }
}

export function clearSavedGame() {
  try {
    window.localStorage.removeItem(SAVED_GAME_KEY);
  } catch {
    // Nothing to clear.
  }
  notify();
}

/** The unfinished local game in localStorage, validated by replaying it. */
export function useSavedGame() {
  const raw = useSyncExternalStore(subscribe, readRaw, () => null);
  return useMemo(() => deserializeGame(raw), [raw]);
}
