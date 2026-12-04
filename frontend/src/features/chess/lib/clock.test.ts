import { describe, expect, it } from "vitest";

import {
  createClock,
  flaggedSide,
  formatClock,
  getTimeControl,
  pressClock,
  startClock,
  stopClock,
  timeLeft,
  type ClockState,
} from "./clock";

const blitz = () => createClock(getTimeControl("3+2")) as ClockState;
const MIN = 60_000;

describe("clock", () => {
  it("has no clock for untimed games", () => {
    expect(createClock(getTimeControl("untimed"))).toBeNull();
  });

  it("only runs for the active side, derived from timestamps", () => {
    const clock = startClock(blitz(), "white", 1_000);
    expect(timeLeft(clock, "white", 11_000)).toBe(3 * MIN - 10_000);
    expect(timeLeft(clock, "black", 11_000)).toBe(3 * MIN);
  });

  it("adds the increment to the side that moved and starts the opponent", () => {
    let clock = startClock(blitz(), "white", 0);
    clock = pressClock(clock, 5_000);
    expect(clock.remaining.white).toBe(3 * MIN - 5_000 + 2_000);
    expect(clock.active).toBe("black");
    expect(timeLeft(clock, "black", 8_000)).toBe(3 * MIN - 3_000);
    clock = pressClock(clock, 8_000);
    expect(clock.remaining.black).toBe(3 * MIN - 3_000 + 2_000);
    expect(clock.active).toBe("white");
  });

  it("does not add increment without increment in the time control", () => {
    let clock = startClock(createClock(getTimeControl("5+0")) as ClockState, "white", 0);
    clock = pressClock(clock, 1_000);
    expect(clock.remaining.white).toBe(5 * MIN - 1_000);
  });

  it("never reports negative time", () => {
    const clock = startClock(blitz(), "white", 0);
    expect(timeLeft(clock, "white", 10 * MIN)).toBe(0);
  });

  it("detects flag fall exactly at zero", () => {
    const clock = startClock(blitz(), "black", 0);
    expect(flaggedSide(clock, 3 * MIN - 1)).toBeNull();
    expect(flaggedSide(clock, 3 * MIN)).toBe("black");
    expect(flaggedSide(clock, 4 * MIN)).toBe("black");
  });

  it("does not rescue a flagged side with increment", () => {
    const clock = pressClock(startClock(blitz(), "white", 0), 3 * MIN + 500);
    expect(clock.remaining.white).toBe(0);
  });

  it("stops and preserves remaining time", () => {
    const stopped = stopClock(startClock(blitz(), "white", 0), 30_000);
    expect(stopped.active).toBeNull();
    expect(timeLeft(stopped, "white", 999_999)).toBe(3 * MIN - 30_000);
    expect(flaggedSide(stopped, 999_999)).toBeNull();
  });

  it("ignores presses while stopped", () => {
    const clock = blitz();
    expect(pressClock(clock, 1_000)).toBe(clock);
  });

  it("formats time", () => {
    expect(formatClock(3 * MIN)).toBe("3:00");
    expect(formatClock(61_001)).toBe("1:02");
    expect(formatClock(10_000)).toBe("0:10");
    expect(formatClock(9_950)).toBe("0:09.9");
    expect(formatClock(-5)).toBe("0:00.0");
    expect(formatClock(90 * MIN)).toBe("1:30:00");
  });
});
