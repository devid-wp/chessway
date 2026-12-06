import { Chess } from "chess.js";
import { describe, expect, it } from "vitest";

import { createRecord, fenAt, playMove } from "@/features/chess/lib/game-record";
import type { MoveEval } from "@/types/api";

import { parseInline, parseMessage } from "./message-parse";
import { resolveMoveRef } from "./move-refs";
import { suggestionsFor } from "./suggestions";
import { parseVariation, playVariation } from "./variation";

const game = (sans: string[], initialFen?: string) => {
  let record = createRecord(initialFen);
  for (const san of sans) {
    const chess = new Chess(fenAt(record, record.moves.length));
    const move = chess.move(san);
    const next = playMove(record, { from: move.from, to: move.to });
    if (!next) throw new Error(`illegal ${san}`);
    record = next.record;
  }
  return record;
};

describe("parseMessage", () => {
  it("splits paragraphs, bullet lists and variation fences", () => {
    const blocks = parseMessage(
      "**Engine facts**\nBlack played 3...Nf6 and lost.\n\n- one\n- two\n\n```variation\nStockfish line: 4.Qxf7#\n4.Qxf7# 1-0\n```\nAfter that.",
    );
    expect(blocks.map((b) => b.type)).toEqual([
      "paragraph",
      "list",
      "variation",
      "variation",
      "paragraph",
    ]);
    expect(blocks[2]).toEqual({ type: "variation", body: "Stockfish line: 4.Qxf7#" });
    const list = blocks[1];
    expect(list?.type === "list" && list.items).toHaveLength(2);
  });

  it("keeps an unterminated fence as text instead of losing the answer", () => {
    const blocks = parseMessage("Intro\n```variation\n4.Qxf7#");
    expect(blocks.length).toBeGreaterThan(0);
    expect(JSON.stringify(blocks)).toContain("Intro");
  });

  it("finds move references with numbers, colours and marks", () => {
    const inline = parseInline("After 14...Qxd4?? and 15. O-O! white is better, not 1.5 points.");
    const moves = inline.filter((i) => i.type === "move");
    expect(moves).toEqual([
      { type: "move", text: "14...Qxd4??", number: 14, color: "black", san: "Qxd4" },
      { type: "move", text: "15. O-O!", number: 15, color: "white", san: "O-O" },
    ]);
  });

  it("renders bold and code and leaves everything else as text (no HTML)", () => {
    expect(parseInline("a **b** `c` <script>")).toEqual([
      { type: "text", text: "a " },
      { type: "bold", text: "b" },
      { type: "text", text: " " },
      { type: "code", text: "c" },
      { type: "text", text: " <script>" },
    ]);
  });
});

describe("variations", () => {
  it("extracts the label and bare SAN moves", () => {
    expect(parseVariation("Stockfish line: 14.Nf3 Nc6 15.Bb5 a6?! 1-0")).toEqual({
      label: "Stockfish line",
      sans: ["Nf3", "Nc6", "Bb5", "a6"],
    });
    expect(parseVariation("14...Qxd4 15.Nxd4").label).toBeNull();
    expect(parseVariation("14...Qxd4 15.Nxd4").sans).toEqual(["Qxd4", "Nxd4"]);
  });

  it("replays a legal line and reports each position", () => {
    const result = playVariation([new Chess().fen()], ["e4", "e5", "Nf3"]);
    expect(result?.ok).toBe(true);
    expect(result?.steps.map((s) => s.label)).toEqual(["1.", "1...", "2."]);
    expect(result?.steps[2]?.fen.startsWith("rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/")).toBe(true);
    expect(result?.steps[0]).toMatchObject({ san: "e4", from: "e2", to: "e4" });
  });

  it("flags a line with an illegal move instead of showing it as real", () => {
    const result = playVariation([new Chess().fen()], ["e4", "e5", "Qh5", "Qxh5"]);
    expect(result).toMatchObject({ ok: false, failedSan: "Qxh5" });
    expect(result?.steps).toHaveLength(3);
  });

  it("tries each start position and keeps the first from which the line is legal", () => {
    const record = game(["e4", "e5", "Nf3"]);
    // Asked at ply 3 (Black to move) but the line starts from the position before 2.Nf3.
    const result = playVariation([fenAt(record, 3), fenAt(record, 2)], ["Nc3", "Nf6"]);
    expect(result?.ok).toBe(true);
    expect(result?.startFen).toBe(fenAt(record, 2));
  });

  it("numbers Black-first lines correctly and ignores invalid starts", () => {
    const black = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
    const result = playVariation(["nonsense", black], ["e5", "Nf3"]);
    expect(result?.steps.map((s) => s.label)).toEqual(["1...", "2."]);
    expect(playVariation([black], [])).toBeNull();
  });
});

describe("move references", () => {
  const record = game(["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "Ng5", "d5"]);

  it("links only to moves the game really contains, with the right ply", () => {
    const at = (number: number, color: "white" | "black", san: string) =>
      resolveMoveRef({ number, color, san }, record.moves, record.initialFen);
    expect(at(1, "white", "e4")).toBe(1);
    expect(at(3, "black", "Nf6")).toBe(6);
    expect(at(4, "black", "d5")).toBe(8);
    expect(at(3, "black", "Nf6")).toBe(6);
    // A variation, a wrong colour and a wrong number never become links.
    expect(at(3, "black", "Nd4")).toBeNull();
    expect(at(3, "white", "Nf6")).toBeNull();
    expect(at(9, "white", "e4")).toBeNull();
  });

  it("matches check marks regardless of notation style and honours Black-first games", () => {
    const fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
    const black = game(["e5", "Nf3", "Nc6"], fen);
    expect(resolveMoveRef({ number: 1, color: "black", san: "e5" }, black.moves, fen)).toBe(1);
    expect(resolveMoveRef({ number: 2, color: "white", san: "Nf3" }, black.moves, fen)).toBe(2);
    expect(resolveMoveRef({ number: 2, color: "black", san: "Nc6" }, black.moves, fen)).toBe(3);
  });
});

describe("suggested questions", () => {
  const move = (over: Partial<MoveEval>): MoveEval =>
    ({
      ply: 6,
      san: "Nf6",
      uci: "g8f6",
      best_move_san: "d5",
      best_move_uci: "d7d5",
      annotation: null,
      ...over,
    }) as MoveEval;

  it("asks why a blunder was bad and compares it with the engine move", () => {
    const list = suggestionsFor(move({ annotation: "blunder" }));
    expect(list[0]).toEqual({ intent: "why_bad", question: "Why was Nf6?? a blunder?" });
    expect(list[1]?.intent).toBe("compare_best");
    expect(list.length).toBeLessThanOrEqual(5);
  });

  it("asks why a brilliant move was brilliant, and never offers that for a plain move", () => {
    expect(
      suggestionsFor(move({ annotation: "brilliant", san: "Bxf7", best_move_uci: "g8f6" }))[0],
    ).toMatchObject({ intent: "why_brilliant" });
    expect(suggestionsFor(move({ annotation: null })).map((s) => s.intent)).not.toContain(
      "why_brilliant",
    );
  });

  it("offers position-level questions at the start and without a move", () => {
    expect(suggestionsFor(null).map((s) => s.intent)).toEqual([
      "threats",
      "ideas",
      "alternatives",
      "similar_advice",
    ]);
  });
});
