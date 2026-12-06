import { describe, expect, it } from "vitest";

import type { Rating } from "@/types/api";

import { describeRating } from "./ratings";

const base: Rating = {
  pool: "blitz",
  rating: 1500,
  deviation: 350,
  volatility: 0.06,
  rated_games: 0,
  provisional: true,
  last_rated_at: null,
};

describe("describeRating", () => {
  it("never presents the unplayed default as a rating", () => {
    const display = describeRating(base);
    expect(display.value).toBeNull();
    expect(display.description).toMatch(/unrated/);
  });

  it("marks provisional ratings", () => {
    const display = describeRating({ ...base, rating: 1612.6, rated_games: 3, deviation: 180 });
    expect(display.value).toBe("1613?");
    expect(display.description).toBe("Blitz: 1613? (provisional), 3 rated games");
  });

  it("shows established ratings plainly", () => {
    const display = describeRating({
      ...base,
      pool: "rapid",
      rating: 1720.2,
      rated_games: 40,
      deviation: 60,
      provisional: false,
    });
    expect(display.value).toBe("1720");
    expect(display.provisional).toBe(false);
  });
});
