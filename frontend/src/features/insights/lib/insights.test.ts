import { describe, expect, it } from "vitest";

import type { GameSummary } from "@/types/api";

import { filterByRange, groupBy, openingGroups, splitOpeningKey } from "./insights";

const NOW = Date.parse("2026-12-05T12:00:00Z");
const game = (over: Partial<GameSummary>): GameSummary =>
  ({
    result: "win",
    user_color: "white",
    opening_name: "Italian Game",
    time_class: "blitz",
    ended_at: "2026-12-01T10:00:00Z",
    ...over,
  }) as GameSummary;

describe("insights", () => {
  it("filters by range", () => {
    const games = [game({}), game({ ended_at: "2026-10-01T10:00:00Z" })];
    expect(filterByRange(games, "30d", NOW)).toHaveLength(1);
    expect(filterByRange(games, "90d", NOW)).toHaveLength(2);
    expect(filterByRange(games, "all", NOW)).toHaveLength(2);
  });

  it("groups openings by colour with real win rates, most played first", () => {
    const groups = openingGroups([
      game({ result: "win" }),
      game({ result: "loss" }),
      game({ opening_name: "Caro-Kann", user_color: "black" }),
      game({ opening_name: null }),
    ]);
    expect(groups.map((g) => g.total)).toEqual([2, 1]);
    expect(groups[0]?.rate).toBe(50);
    expect(splitOpeningKey(groups[1]!.key)).toEqual({ name: "Caro-Kann", color: "black" });
  });

  it("groups by an arbitrary key", () => {
    expect(groupBy([game({}), game({ time_class: "rapid" })], (g) => g.time_class)).toHaveLength(2);
  });
});
