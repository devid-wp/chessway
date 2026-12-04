"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  createClock,
  flaggedSide,
  pressClock,
  startClock,
  stopClock,
  timeLeft,
  type ClockState,
  type TimeControl,
} from "../lib/clock";
import type { PlayerColor } from "../lib/types";

const TICK_MS = 100;

/** Monotonic milliseconds; unaffected by system clock changes. */
export const clockNow = () => performance.now();

/**
 * React binding for the pure clock in `lib/clock`. The interval only
 * refreshes the display and checks for flag fall; remaining time is always
 * derived from timestamps, so throttled background tabs stay accurate.
 * When a flag falls the clock stops itself and calls `onFlag` once.
 */
export function useGameClock(onFlag: (color: PlayerColor) => void) {
  const [clock, setClock] = useState<ClockState | null>(null);
  const [now, setNow] = useState(0);
  const onFlagRef = useRef(onFlag);

  useEffect(() => {
    onFlagRef.current = onFlag;
  }, [onFlag]);

  useEffect(() => {
    if (!clock || clock.active === null) return;
    const tick = () => {
      const t = clockNow();
      setNow(t);
      const flagged = flaggedSide(clock, t);
      if (flagged) {
        setClock(stopClock(clock, t));
        onFlagRef.current(flagged);
      }
    };
    const id = window.setInterval(tick, TICK_MS);
    // Background tabs throttle timers; re-check as soon as the tab is visible.
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [clock]);

  const reset = useCallback((control: TimeControl) => setClock(createClock(control)), []);

  /** Restores a saved clock; the side to move resumes from now. */
  const restore = useCallback((saved: ClockState | null, t: number) => {
    if (!saved) return setClock(null);
    const stopped: ClockState = { ...saved, active: null, since: null };
    setClock(saved.active ? startClock(stopped, saved.active, t) : stopped);
  }, []);

  /** Call after a move by `mover`. The first move starts the opponent's clock without increment. */
  const afterMove = useCallback((mover: PlayerColor, t: number) => {
    setClock((current) => {
      if (!current) return current;
      if (current.active === null)
        return startClock(current, mover === "white" ? "black" : "white", t);
      return pressClock(current, t);
    });
  }, []);

  const stop = useCallback((t: number) => {
    setClock((current) => (current ? stopClock(current, t) : current));
  }, []);

  const display = (color: PlayerColor): number | null =>
    clock ? timeLeft(clock, color, Math.max(now, clock.since ?? 0)) : null;

  return { clock, display, reset, restore, afterMove, stop };
}
