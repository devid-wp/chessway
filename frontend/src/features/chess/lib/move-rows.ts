import type { PlayedMove } from "./types";

export interface MoveCell {
  san: string;
  /** Half-moves played once this move is on the board: what selecting it shows. */
  ply: number;
}

export interface MoveRow {
  number: number;
  white?: MoveCell;
  black?: MoveCell;
}

/** Groups moves into numbered rows, honouring a start position with Black to move. */
export function toRows(moves: readonly PlayedMove[], initialFen: string): MoveRow[] {
  const fields = initialFen.split(" ");
  let number = Number(fields[5]) || 1;
  const rows: MoveRow[] = [];
  let current: MoveRow | null = null;
  moves.forEach((move, index) => {
    const entry = { san: move.san, ply: index + 1 };
    if (move.color === "w") {
      current = { number, white: entry };
      rows.push(current);
    } else {
      if (!current || current.black) {
        current = { number };
        rows.push(current);
      }
      current.black = entry;
      number += 1;
      current = null;
    }
  });
  return rows;
}
