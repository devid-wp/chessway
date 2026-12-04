import { describe, expect, it } from "vitest";

import {
  capturedPieces,
  chessAt,
  checkedKingSquare,
  createRecord,
  fenAt,
  isPromotionMove,
  legalMovesFrom,
  materialBalance,
  playMove,
} from "./game-record";
import type { GameRecord, MoveInput } from "./types";

function play(moves: readonly (string | MoveInput)[], fen?: string): GameRecord {
  let record = createRecord(fen);
  for (const move of moves) {
    const input: MoveInput =
      typeof move === "string" ? { from: move.slice(0, 2), to: move.slice(2, 4) } : move;
    const result = playMove(record, input);
    if (!result) throw new Error(`Illegal move in test setup: ${JSON.stringify(move)}`);
    record = result.record;
  }
  return record;
}

const pieceAt = (record: GameRecord, square: string) =>
  chessAt(record).get(square as Parameters<ReturnType<typeof chessAt>["get"]>[0]);

describe("legal and illegal moves", () => {
  it("plays a legal opening move and records SAN", () => {
    const result = playMove(createRecord(), { from: "e2", to: "e4" });
    expect(result?.move.san).toBe("e4");
    expect(result?.record.moves).toHaveLength(1);
  });

  it("rejects moves that break piece movement rules", () => {
    expect(playMove(createRecord(), { from: "e2", to: "e5" })).toBeNull();
    expect(playMove(createRecord(), { from: "g1", to: "g3" })).toBeNull();
    expect(playMove(createRecord(), { from: "e7", to: "e5" })).toBeNull(); // wrong side
  });

  it("rejects moving a pinned piece", () => {
    // The e2 knight is pinned to the king by the e8 rook.
    const fen = "4r1k1/8/8/8/8/8/4N3/4K3 w - - 0 1";
    expect(playMove(createRecord(fen), { from: "e2", to: "c3" })).toBeNull();
    expect(legalMovesFrom(fen, "e2")).toHaveLength(0);
  });

  it("requires escaping check", () => {
    const fen = "4k3/8/8/8/8/8/3PP3/r3K3 w - - 0 1";
    expect(playMove(createRecord(fen), { from: "d2", to: "d3" })).toBeNull();
    expect(playMove(createRecord(fen), { from: "e1", to: "f2" })).not.toBeNull();
  });

  it("does not mutate the original record", () => {
    const record = createRecord();
    playMove(record, { from: "e2", to: "e4" });
    expect(record.moves).toHaveLength(0);
  });

  it("truncates later moves when playing from an earlier ply", () => {
    const record = play(["e2e4", "e7e5", "g1f3"]);
    const result = playMove(record, { from: "d2", to: "d4" }, 2);
    expect(result?.record.moves.map((m) => m.san)).toEqual(["e4", "e5", "d4"]);
  });
});

describe("castling", () => {
  const fen = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1";

  it("castles kingside and queenside", () => {
    const short = play(["e1g1"], fen);
    expect(short.moves[0]?.san).toBe("O-O");
    expect(pieceAt(short, "f1")).toEqual({ type: "r", color: "w" });

    const long = play(["e1c1"], fen);
    expect(long.moves[0]?.san).toBe("O-O-O");
    expect(pieceAt(long, "d1")).toEqual({ type: "r", color: "w" });
  });

  it("forbids castling through an attacked square", () => {
    const attacked = "4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1";
    expect(playMove(createRecord(attacked), { from: "e1", to: "g1" })).toBeNull();
    expect(playMove(createRecord(attacked), { from: "e1", to: "c1" })).not.toBeNull();
  });

  it("forbids castling out of check", () => {
    const checked = "4r1k1/8/8/8/8/8/8/R3K2R w KQ - 0 1";
    expect(playMove(createRecord(checked), { from: "e1", to: "g1" })).toBeNull();
    expect(playMove(createRecord(checked), { from: "e1", to: "c1" })).toBeNull();
    expect(playMove(createRecord(checked), { from: "e1", to: "f2" })).not.toBeNull();
  });

  it("loses castling rights after the king moves", () => {
    const record = play(["e1f1", "e8f8", "f1e1", "f8e8"], fen);
    expect(playMove(record, { from: "e1", to: "g1" })).toBeNull();
  });

  it("loses castling rights on one side after that rook moves", () => {
    const record = play(["h1h2", "a8a7"], fen);
    expect(playMove(record, { from: "e1", to: "g1" })).toBeNull();
    expect(playMove(record, { from: "e1", to: "c1" })).not.toBeNull();
  });
});

describe("en passant", () => {
  it("captures en passant immediately after a double pawn push", () => {
    const record = play(["e2e4", "a7a6", "e4e5", "d7d5", "e5d6"]);
    const last = record.moves.at(-1);
    expect(last?.san).toBe("exd6");
    expect(last?.captured).toBe("p");
    expect(pieceAt(record, "d5")).toBeUndefined();
  });

  it("is no longer available one move later", () => {
    const record = play(["e2e4", "a7a6", "e4e5", "d7d5", "g1f3", "h7h6"]);
    expect(playMove(record, { from: "e5", to: "d6" })).toBeNull();
  });

  it("is not available after a single-step pawn move", () => {
    const record = play(["e2e4", "d7d6", "e4e5", "d6d5"]);
    expect(playMove(record, { from: "e5", to: "d6" })).toBeNull();
  });
});

describe("promotion", () => {
  const fen = "1r5k/P7/8/8/8/8/8/7K w - - 0 1";

  it("detects promotion moves, including capturing promotions", () => {
    expect(isPromotionMove(fen, "a7", "a8")).toBe(true);
    expect(isPromotionMove(fen, "a7", "b8")).toBe(true);
    expect(isPromotionMove(fen, "h1", "h2")).toBe(false);
  });

  it("promotes to the chosen piece, including underpromotion", () => {
    for (const piece of ["q", "r", "b", "n"] as const) {
      const record = play([{ from: "a7", to: "a8", promotion: piece }], fen);
      expect(record.moves[0]?.promotion).toBe(piece);
      expect(pieceAt(record, "a8")).toEqual({ type: piece, color: "w" });
    }
  });

  it("records a capturing promotion with check in SAN", () => {
    const record = play([{ from: "a7", to: "b8", promotion: "q" }], fen);
    expect(record.moves[0]?.san).toBe("axb8=Q+");
    expect(record.moves[0]?.captured).toBe("r");
  });

  it("counts promoted material from the board", () => {
    const record = play([{ from: "a7", to: "b8", promotion: "q" }], fen);
    expect(materialBalance(fenAt(record, 1))).toBe(9);
  });
});

describe("board helpers", () => {
  it("returns positions by ply", () => {
    const record = play(["e2e4", "e7e5"]);
    expect(fenAt(record, 0)).toBe(record.initialFen);
    expect(fenAt(record, 2)).toBe(record.moves[1]?.after);
    expect(fenAt(record, 99)).toBe(record.moves[1]?.after);
  });

  it("finds the checked king", () => {
    const record = play(["f2f3", "e7e5", "g2g4", "d8h4"]);
    expect(checkedKingSquare(fenAt(record, 4))).toBe("e1");
    expect(checkedKingSquare(fenAt(record, 2))).toBeNull();
  });

  it("lists captured pieces per capturing side", () => {
    const record = play(["e2e4", "d7d5", "e4d5", "d8d5", "b1c3", "d5a2", "a1a2"]);
    expect(capturedPieces(record.moves)).toEqual({ white: ["q", "p"], black: ["p", "p"] });
  });
});
