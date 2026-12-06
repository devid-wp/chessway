import { Chess } from "chess.js";
import { describe, expect, it } from "vitest";

import type { AnnotationKind, MoveEval } from "@/types/api";

import { toPlayedMove } from "./game-record";
import {
  ANNOTATIONS,
  ANNOTATION_ORDER,
  NO_FILTER,
  annotationsByPly,
  filterPlies,
  isFiltering,
  sanWithSymbol,
  toggleKind,
} from "./move-annotations";
import { toRows } from "./move-rows";
import { parsePgn } from "./notation";

const eval_ = (ply: number, color: "white" | "black", annotation: AnnotationKind | null) =>
  ({ ply, color, san: `m${ply}`, annotation, symbol: null }) as MoveEval;

describe("annotation table", () => {
  it("uses the traditional symbols, one per kind", () => {
    expect(ANNOTATION_ORDER.map((kind) => ANNOTATIONS[kind].symbol)).toEqual([
      "!!",
      "!",
      "!?",
      "?!",
      "?",
      "??",
    ]);
    const colours = ANNOTATION_ORDER.map((kind) => ANNOTATIONS[kind].text);
    expect(new Set(colours).size).toBe(6); // every annotation has its own colour
    expect(ANNOTATIONS.brilliant.text).toContain("emerald");
  });

  it("writes SAN with its symbol, and plain SAN without one", () => {
    expect(sanWithSymbol("Bxf7", "brilliant")).toBe("Bxf7!!");
    expect(sanWithSymbol("Nf3", "good")).toBe("Nf3!");
    expect(sanWithSymbol("Qe2", "interesting")).toBe("Qe2!?");
    expect(sanWithSymbol("a6", "dubious")).toBe("a6?!");
    expect(sanWithSymbol("Rxe4", "mistake")).toBe("Rxe4?");
    expect(sanWithSymbol("Qxd4", "blunder")).toBe("Qxd4??");
    expect(sanWithSymbol("e4", null)).toBe("e4");
  });
});

describe("filtering by annotation", () => {
  const moves = [
    eval_(1, "white", null),
    eval_(2, "black", "blunder"),
    eval_(3, "white", "brilliant"),
    eval_(4, "black", "dubious"),
    eval_(5, "white", "blunder"),
    eval_(6, "black", "good"),
  ];

  it("keeps every ply when nothing is selected", () => {
    expect(isFiltering(NO_FILTER)).toBe(false);
    expect(filterPlies(moves, NO_FILTER, "white")).toEqual([1, 2, 3, 4, 5, 6]);
  });

  it("keeps only the selected annotations, in game order", () => {
    const blunders = toggleKind(NO_FILTER, "blunder");
    expect(filterPlies(moves, blunders, "white")).toEqual([2, 5]);
    expect(filterPlies(moves, toggleKind(blunders, "brilliant"), "white")).toEqual([2, 3, 5]);
    expect(filterPlies(moves, toggleKind(blunders, "blunder"), "white")).toHaveLength(6);
  });

  it("can be limited to the player's own moves", () => {
    const mine = { ...toggleKind(NO_FILTER, "blunder"), side: "mine" as const };
    expect(isFiltering(mine)).toBe(true);
    expect(filterPlies(moves, mine, "white")).toEqual([5]);
    expect(filterPlies(moves, mine, "black")).toEqual([2]);
  });

  it("maps only annotated plies", () => {
    expect(annotationsByPly(moves)).toEqual({
      2: "blunder",
      3: "brilliant",
      4: "dubious",
      5: "blunder",
      6: "good",
    });
    expect(annotationsByPly(null)).toEqual({});
  });
});

describe("board navigation from annotated moves", () => {
  const PGN = `[Event "x"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 1-0`;

  it("each move cell selects exactly the ply it is annotated at, and that ply's position", () => {
    const parsed = parsePgn(PGN);
    if (!parsed.ok) throw new Error(parsed.error);
    const { record } = parsed.value;
    const rows = toRows(record.moves, record.initialFen);
    const annotations: Record<number, AnnotationKind> = { 6: "blunder", 8: "good", 9: "brilliant" };

    const clicked: { san: string; ply: number; kind?: AnnotationKind }[] = [];
    for (const row of rows) {
      for (const cell of [row.white, row.black]) {
        if (cell) clicked.push({ san: cell.san, ply: cell.ply, kind: annotations[cell.ply] });
      }
    }
    // Selecting a cell shows the position after that exact move.
    for (const { san, ply } of clicked) {
      const replay = new Chess();
      record.moves.slice(0, ply).forEach((m) => replay.move(m.lan));
      expect(record.moves[ply - 1]?.san).toBe(san);
      expect(record.moves[ply - 1]?.after).toBe(replay.fen());
    }
    expect(
      clicked.filter((c) => c.kind).map((c) => `${c.san}${sanWithSymbol("", c.kind)}`),
    ).toEqual(["Nf6??", "d5!", "exd5!!"]);
    expect(clicked.map((c) => c.ply)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  });

  it("numbers rows correctly when Black moves first", () => {
    const fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
    const chess = new Chess(fen);
    const moves = [chess.move("e5"), chess.move("Nf3"), chess.move("Nc6")].map(toPlayedMove);
    const rows = toRows(moves, fen);
    expect(rows.map((r) => [r.number, r.white?.ply, r.black?.ply])).toEqual([
      [1, undefined, 1],
      [2, 2, 3],
    ]);
  });
});
