import { Chess } from "chess.js";
import { describe, expect, it } from "vitest";

import { chessAt, createRecord, playMove } from "./game-record";
import { boardOutcome, canStillMate, describeOutcome, timeoutOutcome } from "./outcome";
import type { GameRecord } from "./types";

function play(moves: readonly string[], fen?: string): GameRecord {
  let record = createRecord(fen);
  for (const lan of moves) {
    const result = playMove(record, { from: lan.slice(0, 2), to: lan.slice(2, 4) });
    if (!result) throw new Error(`Illegal move in test setup: ${lan}`);
    record = result.record;
  }
  return record;
}

describe("checkmate", () => {
  it("detects fool's mate as a Black win", () => {
    const outcome = boardOutcome(chessAt(play(["f2f3", "e7e5", "g2g4", "d8h4"])));
    expect(outcome).toEqual({ result: "0-1", reason: "checkmate", winner: "black" });
  });

  it("detects a back-rank mate as a White win", () => {
    const record = play(["a1a8"], "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1");
    expect(boardOutcome(chessAt(record))?.result).toBe("1-0");
  });

  it("does not report check as checkmate", () => {
    const record = play(["a1a8"], "6k1/6pp/8/8/8/8/8/R5K1 w - - 0 1");
    expect(boardOutcome(chessAt(record))).toBeNull();
  });
});

describe("draws", () => {
  it("detects stalemate", () => {
    const record = play(["f1f7"], "7k/8/6K1/8/8/8/8/5Q2 w - - 0 1");
    expect(boardOutcome(chessAt(record))?.reason).toBe("stalemate");
  });

  it("detects insufficient material after the last capture", () => {
    const record = play(["e3d4"], "8/8/4k3/8/3n4/4K3/8/8 w - - 0 1");
    expect(boardOutcome(chessAt(record))?.reason).toBe("insufficient-material");
  });

  it("treats king and bishop versus king as insufficient", () => {
    expect(boardOutcome(new Chess("8/8/4k3/8/8/4KB2/8/8 w - - 0 1"))?.reason).toBe(
      "insufficient-material",
    );
  });

  it("does not treat king and rook versus king as insufficient", () => {
    expect(boardOutcome(new Chess("8/8/4k3/8/8/4KR2/8/8 w - - 0 1"))).toBeNull();
  });

  it("detects threefold repetition", () => {
    const shuffle = ["g1f3", "g8f6", "f3g1", "f6g8"];
    const twice = play([...shuffle, ...shuffle.slice(0, 3)]);
    expect(boardOutcome(chessAt(twice))).toBeNull();
    const thrice = play([...shuffle, ...shuffle]);
    expect(boardOutcome(chessAt(thrice))?.reason).toBe("threefold-repetition");
  });

  it("detects the fifty-move rule", () => {
    const fen = "8/8/4k3/8/8/4K3/8/R7 w - - 99 80";
    expect(boardOutcome(chessAt(createRecord(fen)))).toBeNull();
    const record = play(["a1a2"], fen);
    expect(boardOutcome(chessAt(record))?.reason).toBe("fifty-move-rule");
  });

  it("resets the fifty-move count after a pawn move", () => {
    const record = play(["e3e4"], "8/8/4k3/8/8/4P3/4K3/R7 w - - 99 80");
    expect(boardOutcome(chessAt(record))).toBeNull();
  });
});

describe("flag fall", () => {
  it("awards the win to the opponent when they can still mate", () => {
    expect(timeoutOutcome("white", "4k3/4p3/8/8/8/8/8/4K3 w - - 0 1")).toEqual({
      result: "0-1",
      reason: "timeout",
      winner: "black",
    });
  });

  it("is a draw when the opponent has only a king", () => {
    expect(timeoutOutcome("white", "4k3/8/8/8/8/8/4PPPP/4K3 w - - 0 1").result).toBe("1/2-1/2");
  });

  it("is a draw for a lone minor piece against a bare king", () => {
    expect(canStillMate("4k3/8/8/8/8/8/8/2B1K3 w - - 0 1", "white")).toBe(false);
    expect(canStillMate("4k3/4p3/8/8/8/8/8/2B1K3 w - - 0 1", "white")).toBe(true);
  });

  it("describes outcomes in words", () => {
    expect(describeOutcome(timeoutOutcome("black", "4k3/8/8/8/8/8/8/R3K3 w - - 0 1")).detail).toBe(
      "White wins on time",
    );
  });
});
