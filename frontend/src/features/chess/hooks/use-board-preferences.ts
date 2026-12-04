"use client";

import { useCallback, useSyncExternalStore } from "react";

import type { BoardTheme } from "../lib/board-themes";

export interface BoardPreferences {
  theme: BoardTheme["id"];
  coordinates: boolean;
}

const STORAGE_KEY = "chessway:board-preferences";
const DEFAULTS: BoardPreferences = { theme: "chessway", coordinates: true };
const listeners = new Set<() => void>();

let cachedRaw: string | null | undefined;
let cachedValue: BoardPreferences = DEFAULTS;

function read(): BoardPreferences {
  let raw: string | null = null;
  try {
    raw = window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return DEFAULTS;
  }
  if (raw === cachedRaw) return cachedValue;
  cachedRaw = raw;
  try {
    const parsed = raw ? (JSON.parse(raw) as Partial<BoardPreferences>) : {};
    cachedValue = {
      theme: ["chessway", "slate", "walnut"].includes(parsed.theme ?? "")
        ? (parsed.theme as BoardTheme["id"])
        : DEFAULTS.theme,
      coordinates: typeof parsed.coordinates === "boolean" ? parsed.coordinates : true,
    };
  } catch {
    cachedValue = DEFAULTS;
  }
  return cachedValue;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY) listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** Board appearance stored in localStorage; defaults during server rendering. */
export function useBoardPreferences() {
  const preferences = useSyncExternalStore(subscribe, read, () => DEFAULTS);

  const update = useCallback((patch: Partial<BoardPreferences>) => {
    const next = { ...read(), ...patch };
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Storage can be unavailable (private mode, quota); the change just won't persist.
    }
    listeners.forEach((listener) => listener());
  }, []);

  return [preferences, update] as const;
}
