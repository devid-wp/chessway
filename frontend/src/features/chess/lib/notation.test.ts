import { describe, expect, it } from "vitest";

import { createRecord, playMove } from "./game-record";
import { exportPgn, looksLikeFen, parseFen, parseGameInput, parsePgn } from "./notation";

const SAMPLE_PGN = `[Event "Casual game"]
[Site "Chessway"]
[Date "2026.12.04"]
[White "Alice"]
[Black "Bob"]
[Result "1-0"]

1. e4 e5 2. Bc4 {Italian idea} Nc6 3. Qh5 Nf6?? 4. Qxf7# 1-0`;

describe("FEN validation", () => {
  it("accepts valid FEN and normalises it", () => {
    // chess.js omits an en-passant square when no en-passant capture is possible.
    const result = parseFen("  rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR   b KQkq e3 0 1 ");
    expect(result).toEqual({
      ok: true,
      value: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    });
  });

  it.each([
    ["", "Enter a FEN string."],
    ["rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP w KQkq - 0 1", "Invalid FEN"],
    ["rnbqkbnr/pppppppp/9/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", "Invalid FEN"],
    ["rnbq1bnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQ - 0 1", "Invalid FEN"],
    ["rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1", "Invalid FEN"],
  ])("rejects %j", (fen, message) => {
    const result = parseFen(fen);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error).toContain(message);
  });

  it("distinguishes FEN from PGN text", () => {
    expect(looksLikeFen("8/8/8/8/8/8/8/K6k w - - 0 1")).toBe(true);
    expect(looksLikeFen(SAMPLE_PGN)).toBe(false);
    expect(looksLikeFen("1. e4 e5")).toBe(false);
    // Malformed FENs are still routed to the FEN parser for a useful error.
    expect(looksLikeFen("rnbqkbnr/pppppppp/8/8 w KQkq - 0 1")).toBe(true);
    expect(looksLikeFen("1/2-1/2")).toBe(false);
  });
});

describe("PGN parsing", () => {
  it("loads headers, moves and comments", () => {
    const result = parsePgn(SAMPLE_PGN);
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.value.headers.White).toBe("Alice");
    expect(result.value.record.moves.map((m) => m.san)).toEqual([
      "e4",
      "e5",
      "Bc4",
      "Nc6",
      "Qh5",
      "Nf6",
      "Qxf7#",
    ]);
  });

  it("loads bare movetext without headers", () => {
    const result = parsePgn("1. d4 d5 2. c4 e6");
    expect(result.ok && result.value.record.moves).toHaveLength(4);
  });

  it("respects a custom starting position", () => {
    const fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1";
    const result = parsePgn(`[SetUp "1"]\n[FEN "${fen}"]\n\n1. e4 Kd7 *`);
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.value.record.initialFen).toBe(fen);
      expect(result.value.record.moves).toHaveLength(2);
    }
  });

  it("reports illegal moves", () => {
    const result = parsePgn("1. e4 e5 2. Ke3");
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error).toBe("Invalid PGN: Invalid move in PGN: Ke3.");
  });

  it("reports empty and move-less input", () => {
    expect(parsePgn("   ").ok).toBe(false);
    expect(parsePgn('[Event "x"]\n\n*').ok).toBe(false);
  });

  it("routes input to the right parser", () => {
    const fenResult = parseGameInput("8/8/8/8/8/8/8/K6k w - - 0 1");
    expect(fenResult.ok && fenResult.value.record.moves).toHaveLength(0);
    expect(parseGameInput("1. e4 e5").ok).toBe(true);
    const garbage = parseGameInput("not chess");
    expect(!garbage.ok && garbage.error).toMatch(/^Invalid PGN/);
    const shortFen = parseGameInput("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP w KQkq - 0 1");
    expect(!shortFen.ok && shortFen.error).toMatch(/^Invalid FEN/);
  });
});

describe("PGN export", () => {
  it("round-trips a played game with result and headers", () => {
    let record = createRecord();
    for (const [from, to] of [
      ["f2", "f3"],
      ["e7", "e5"],
      ["g2", "g4"],
      ["d8", "h4"],
    ] as const) {
      record = playMove(record, { from, to })!.record;
    }
    const pgn = exportPgn(record, {
      outcome: { result: "0-1", reason: "checkmate", winner: "black" },
      date: new Date(2026, 11, 4),
    });
    expect(pgn).toContain('[Result "0-1"]');
    expect(pgn).toContain('[Date "2026.12.04"]');
    expect(pgn).toContain("2. g4 Qh4# 0-1");

    const parsed = parsePgn(pgn);
    expect(parsed.ok && parsed.value.record.moves.map((m) => m.san)).toEqual([
      "f3",
      "e5",
      "g4",
      "Qh4#",
    ]);
  });

  it("keeps a loaded result when no board outcome is given", () => {
    const loaded = parsePgn('[White "A"]\n[Black "B"]\n[Result "1-0"]\n\n1. e4 e5 1-0');
    expect(loaded.ok).toBe(true);
    if (!loaded.ok) return;
    const pgn = exportPgn(loaded.value.record, { headers: loaded.value.headers });
    expect(pgn).toContain('[Result "1-0"]');
    expect(pgn).toMatch(/1\. e4 e5 1-0$/);
  });

  it("marks unfinished games with *", () => {
    const record = playMove(createRecord(), { from: "e2", to: "e4" })!.record;
    expect(exportPgn(record)).toMatch(/1\. e4 \*$/);
  });

  it("includes SetUp and FEN for custom positions", () => {
    const fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1";
    const record = playMove(createRecord(fen), { from: "e2", to: "e4" })!.record;
    const pgn = exportPgn(record);
    expect(pgn).toContain(`[FEN "${fen}"]`);
    const parsed = parsePgn(pgn);
    expect(parsed.ok && parsed.value.record.initialFen).toBe(fen);
  });
});

describe("FEN sanity beyond chess.js", () => {
  it("rejects positions where the side not to move is in check", () => {
    const result = parseFen("4k3/8/8/8/8/8/8/r3K3 b - - 0 1");
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error).toContain("not to move is in check");
  });

  it("drops castling rights that the position cannot support", () => {
    const result = parseFen("4k3/8/8/8/8/8/8/4K3 w KQkq - 0 1");
    expect(result.ok && result.value).toBe("4k3/8/8/8/8/8/8/4K3 w - - 0 1");
    const loaded = parseGameInput("4k3/8/8/8/8/8/8/4K3 w K - 0 1");
    expect(loaded.ok).toBe(true);
    if (loaded.ok) {
      expect(playMove(loaded.value.record, { from: "e1", to: "g1" })).toBeNull();
    }
  });

  it("keeps castling rights that are backed by king and rook", () => {
    const result = parseFen("r3k2r/8/8/8/8/8/8/R3K2R w Kq - 0 1");
    expect(result.ok && result.value).toBe("r3k2r/8/8/8/8/8/8/R3K2R w Kq - 0 1");
  });

  it("does not double-prefix chess.js error messages", () => {
    const result = parseFen("P3k3/8/8/8/8/8/8/4K3 w - - 0 1");
    expect(!result.ok && result.error).toBe("Invalid FEN: Some pawns are on the edge rows.");
  });
});
