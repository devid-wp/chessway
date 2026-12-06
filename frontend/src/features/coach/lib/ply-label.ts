import type { PlayedMove } from "@/features/chess/lib/types";

/** "14...Qxd4" / "3.Bc4" for the move that led to `ply` (null at the start position). */
export function plyLabel(moves: readonly PlayedMove[], ply: number): string | null {
  const move = moves[ply - 1];
  if (!move) return null;
  const number = Math.ceil(ply / 2);
  return `${number}${move.color === "w" ? "." : "..."}${move.san}`;
}
