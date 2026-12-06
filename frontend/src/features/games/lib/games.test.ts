import { describe, expect, it } from "vitest";

import { describeEval, formatEval, whiteWinChance } from "./evaluation";
import { filtersToParams, isFiltered, parseFilters } from "./filters";

const pos = (cp: number | null, mate: number | null = null, turn: "white" | "black" = "white") => ({
  cp,
  mate,
  turn,
  terminal: null,
});

describe("whiteWinChance", () => {
  it("maps centipawns and mates to a percentage", () => {
    expect(whiteWinChance(pos(0))).toBe(50);
    expect(whiteWinChance(pos(300))).toBeGreaterThan(75);
    expect(whiteWinChance(pos(-300))).toBeLessThan(25);
    expect(whiteWinChance(pos(null, 2))).toBe(100);
    expect(whiteWinChance(pos(null, -1))).toBe(0);
    expect(whiteWinChance(pos(null, 0, "black"))).toBe(100);
    expect(whiteWinChance(pos(null))).toBe(50);
  });
});

describe("formatEval", () => {
  it("formats engine scores", () => {
    expect(formatEval(pos(125))).toBe("+1.25");
    expect(formatEval(pos(-40))).toBe("−0.40");
    expect(formatEval(pos(0))).toBe("0.00");
    expect(formatEval(pos(null, 3))).toBe("#3");
    expect(formatEval(pos(null, -2))).toBe("#−2");
    expect(formatEval({ ...pos(null, 0, "black"), terminal: "checkmate" })).toBe("1–0");
    expect(formatEval({ ...pos(0), terminal: "stalemate" })).toBe("½–½");
  });
});

describe("filters", () => {
  it("round-trips through the URL and ignores junk", () => {
    const filters = parseFilters(new URLSearchParams("result=win&time=blitz&q=sicilian&page=3"));
    expect(filters).toEqual({ result: "win", timeClass: "blitz", q: "sicilian", page: 3 });
    expect(filtersToParams(filters).toString()).toBe("result=win&time=blitz&q=sicilian&page=3");

    const junk = parseFilters(new URLSearchParams("result=won&time=classical&page=-2"));
    expect(junk).toEqual({ result: undefined, timeClass: undefined, q: "", page: 1 });
    expect(isFiltered(junk)).toBe(false);
    expect(filtersToParams(junk).toString()).toBe("");
  });
});

describe("describeEval", () => {
  it("words the engine score without inventing one", () => {
    expect(describeEval(pos(10))).toBe("Equal position");
    expect(describeEval(pos(145))).toBe("White is better");
    expect(describeEval(pos(-60))).toBe("Black is slightly better");
    expect(describeEval(pos(-450))).toBe("Black is winning");
    expect(describeEval(pos(null, 3))).toBe("White mates in 3");
    expect(describeEval(pos(null))).toBe("No evaluation");
  });
});
