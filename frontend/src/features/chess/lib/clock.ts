import type { PlayerColor } from "./types";

/**
 * Chess clock as pure data. Time is never decremented by a timer: each side
 * keeps the time remaining when its turn began plus a timestamp, and the
 * current value is derived from `now`. Timer ticks only trigger re-renders.
 * All functions take `now` (milliseconds, monotonic) so they are testable.
 */

export interface TimeControl {
  id: "untimed" | "3+2" | "5+0" | "10+0";
  label: string;
  category: string;
  initialMs: number | null;
  incrementMs: number;
}

export const TIME_CONTROLS: readonly TimeControl[] = [
  { id: "untimed", label: "Untimed", category: "No clock", initialMs: null, incrementMs: 0 },
  { id: "3+2", label: "3+2", category: "Blitz", initialMs: 3 * 60_000, incrementMs: 2_000 },
  { id: "5+0", label: "5+0", category: "Blitz", initialMs: 5 * 60_000, incrementMs: 0 },
  { id: "10+0", label: "10+0", category: "Rapid", initialMs: 10 * 60_000, incrementMs: 0 },
];

export function getTimeControl(id: string): TimeControl {
  return TIME_CONTROLS.find((tc) => tc.id === id) ?? TIME_CONTROLS[0]!;
}

export interface ClockState {
  /** Time left for each side at the moment `since` was recorded. */
  remaining: Record<PlayerColor, number>;
  /** Side whose clock is running, or null when stopped. */
  active: PlayerColor | null;
  since: number | null;
  incrementMs: number;
}

export function createClock(control: TimeControl): ClockState | null {
  if (control.initialMs === null) return null;
  return {
    remaining: { white: control.initialMs, black: control.initialMs },
    active: null,
    since: null,
    incrementMs: control.incrementMs,
  };
}

/** Time left for `color` at `now`, never negative. */
export function timeLeft(clock: ClockState, color: PlayerColor, now: number): number {
  const base = clock.remaining[color];
  if (clock.active !== color || clock.since === null) return Math.max(0, base);
  return Math.max(0, base - Math.max(0, now - clock.since));
}

/** Starts (or resumes) `color`'s clock without adding increment. */
export function startClock(clock: ClockState, color: PlayerColor, now: number): ClockState {
  const committed = stopClock(clock, now);
  return { ...committed, active: color, since: now };
}

/** Stops the running clock, committing the elapsed time. */
export function stopClock(clock: ClockState, now: number): ClockState {
  if (clock.active === null) return clock;
  return {
    ...clock,
    remaining: { ...clock.remaining, [clock.active]: timeLeft(clock, clock.active, now) },
    active: null,
    since: null,
  };
}

/**
 * The running side completed a move: commit its time, add the increment and
 * start the opponent's clock. A side that has already flagged gets nothing.
 */
export function pressClock(clock: ClockState, now: number): ClockState {
  const mover = clock.active;
  if (mover === null) return clock;
  const left = timeLeft(clock, mover, now);
  const next: PlayerColor = mover === "white" ? "black" : "white";
  return {
    ...clock,
    remaining: { ...clock.remaining, [mover]: left > 0 ? left + clock.incrementMs : 0 },
    active: next,
    since: now,
  };
}

/** The side whose flag has fallen at `now`, if any. */
export function flaggedSide(clock: ClockState, now: number): PlayerColor | null {
  if (clock.active === null) return null;
  return timeLeft(clock, clock.active, now) <= 0 ? clock.active : null;
}

/** mm:ss, with tenths under ten seconds; h:mm:ss for long controls. */
export function formatClock(ms: number): string {
  const clamped = Math.max(0, ms);
  if (clamped < 10_000) {
    const tenths = Math.floor(clamped / 100);
    return `0:0${Math.floor(tenths / 10)}.${tenths % 10}`;
  }
  const totalSeconds = Math.ceil(clamped / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = String(totalSeconds % 60).padStart(2, "0");
  return hours > 0
    ? `${hours}:${String(minutes).padStart(2, "0")}:${seconds}`
    : `${minutes}:${seconds}`;
}
