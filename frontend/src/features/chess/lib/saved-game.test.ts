import { describe, expect, it } from "vitest";

import { createRecord, playMove } from "./game-record";
import { deserializeGame, serializeGame } from "./saved-game";
import type { GameRecord } from "./types";

function play(lans: string[]): GameRecord {
  let record = createRecord();
  for (const lan of lans) {
    record = playMove(record, {
      from: lan.slice(0, 2),
      to: lan.slice(2, 4),
      ...(lan[4] ? { promotion: lan[4] as "q" } : {}),
    })!.record;
  }
  return record;
}

describe("saved local game", () => {
  it("round-trips moves, settings and clock", () => {
    const record = play(["e2e4", "e7e5", "g1f3"]);
    const raw = serializeGame({ orientation: "black", timeControl: "3+2" }, record, {
      white: 170_000,
      black: 175_500,
      active: "black",
    });
    const restored = deserializeGame(raw);
    expect(restored?.settings).toEqual({ orientation: "black", timeControl: "3+2" });
    expect(restored?.record.moves.map((m) => m.san)).toEqual(["e4", "e5", "Nf3"]);
    expect(restored?.clock).toEqual({
      remaining: { white: 170_000, black: 175_500 },
      active: "black",
      since: null,
      incrementMs: 2_000,
    });
  });

  it("restores untimed games without a clock", () => {
    const raw = serializeGame(
      { orientation: "white", timeControl: "untimed" },
      play(["d2d4"]),
      null,
    );
    expect(deserializeGame(raw)?.clock).toBeNull();
  });

  it("restores promotions", () => {
    const fen = "4k3/P7/8/8/8/8/7P/4K3 w - - 0 1";
    const record = playMove(createRecord(fen), { from: "a7", to: "a8", promotion: "n" })!.record;
    const raw = serializeGame({ orientation: "white", timeControl: "untimed" }, record, null);
    expect(deserializeGame(raw)?.record.moves[0]?.san).toBe("a8=N");
  });

  it.each([
    ["garbage", "not json"],
    ["wrong version", JSON.stringify({ version: 99 })],
    [
      "illegal move",
      JSON.stringify({
        version: 1,
        settings: { orientation: "white", timeControl: "untimed" },
        initialFen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        moves: ["e2e5"],
        clock: null,
      }),
    ],
    [
      "flagged clock",
      JSON.stringify({
        version: 1,
        settings: { orientation: "white", timeControl: "5+0" },
        initialFen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        moves: ["e2e4"],
        clock: { white: 0, black: 1000, active: "white" },
      }),
    ],
  ])("rejects %s", (_name, raw) => {
    expect(deserializeGame(raw)).toBeNull();
  });

  it("does not restore a finished game", () => {
    const record = play(["f2f3", "e7e5", "g2g4", "d8h4"]);
    const raw = serializeGame({ orientation: "white", timeControl: "untimed" }, record, null);
    expect(deserializeGame(raw)).toBeNull();
  });
});
