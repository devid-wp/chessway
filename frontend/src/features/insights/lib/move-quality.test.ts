import { describe, expect, it } from "vitest";

import { errorRate, readiness, relativeShare } from "./move-quality";

describe("move quality helpers", () => {
  it("reports progress towards the minimum number of analysed games", () => {
    expect(readiness({ analyzed_games: 0, min_games: 3 })).toBe(0);
    expect(readiness({ analyzed_games: 1, min_games: 3 })).toBe(33);
    expect(readiness({ analyzed_games: 7, min_games: 3 })).toBe(100);
  });

  it("computes errors per 100 moves only from real counts", () => {
    const counts = { brilliant: 1, good: 2, interesting: 0, dubious: 5, mistake: 3, blunder: 2 };
    expect(errorRate({ counts, moves_analyzed: 100 })).toBe(10);
    expect(errorRate({ counts: null, moves_analyzed: null })).toBeNull();
    expect(errorRate({ counts, moves_analyzed: 0 })).toBeNull();
  });

  it("scales category bars to the most frequent category", () => {
    expect(relativeShare(10, 10)).toBe(100);
    expect(relativeShare(5, 10)).toBe(50);
    expect(relativeShare(0, 10)).toBe(4);
    expect(relativeShare(3, 0)).toBe(0);
  });
});
