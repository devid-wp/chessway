import { describe, expect, it } from "vitest";

import type { Rating } from "@/types/api";

import { mainRating, tally, winRate } from "./stats";

const rating = (pool: Rating["pool"], value: number, games: number): Rating => ({
  pool,
  rating: value,
  deviation: 50,
  volatility: 0.06,
  rated_games: games,
  provisional: false,
  last_rated_at: null,
});

describe("dashboard stats", () => {
  it("tallies results and computes a win rate", () => {
    const record = tally([
      { result: "win" },
      { result: "win" },
      { result: "loss" },
      { result: "draw" },
    ]);
    expect(record).toEqual({ win: 2, draw: 1, loss: 1, total: 4 });
    expect(winRate(record)).toBe(50);
  });

  it("has no win rate without games", () => {
    expect(winRate(tally([]))).toBeNull();
  });

  it("picks the most played rated pool and ignores unplayed pools", () => {
    expect(
      mainRating([rating("bullet", 1500, 0), rating("blitz", 1400, 3), rating("rapid", 1600, 9)])
        ?.pool,
    ).toBe("rapid");
    expect(mainRating([rating("bullet", 1500, 0)])).toBeNull();
  });
});
