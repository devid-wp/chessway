import { toRows } from "@/features/chess/lib/move-rows";
import type { PlayedMove } from "@/features/chess/lib/types";

import { bareSan } from "./message-parse";

/**
 * The ply (half-moves played) a reference like "14...Qxd4" points to in THIS game, or
 * null if the game has no such move. A reference to a move the game never contained
 * (an alternative, or a mistake of the model) is never turned into a link.
 */
export function resolveMoveRef(
  ref: { number: number; color: "white" | "black"; san: string },
  moves: readonly PlayedMove[],
  initialFen: string,
): number | null {
  const row = toRows(moves, initialFen).find((candidate) => candidate.number === ref.number);
  const cell = ref.color === "white" ? row?.white : row?.black;
  return cell && bareSan(cell.san) === bareSan(ref.san) ? cell.ply : null;
}
