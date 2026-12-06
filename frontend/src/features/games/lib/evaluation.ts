import type { MoveClassification, PositionEval } from "@/types/api";

/**
 * Display helpers for stored engine output. Nothing here evaluates chess
 * positions: every number comes from the server's Stockfish analysis.
 */

/** Lichess's logistic fit; must match `app.modules.analysis.evaluation`. */
const WIN_CHANCE_K = 0.00368208;

/** White's winning chance in percent (0-100). */
export function whiteWinChance(position: Pick<PositionEval, "cp" | "mate" | "turn">): number {
  if (position.mate !== null) {
    if (position.mate > 0) return 100;
    if (position.mate < 0) return 0;
    return position.turn === "white" ? 0 : 100; // mate 0: side to move is mated
  }
  if (position.cp === null) return 50;
  return 50 + 50 * (2 / (1 + Math.exp(-WIN_CHANCE_K * position.cp)) - 1);
}

/** "+1.25", "−0.40", "0.00", "#3", "#−2", "1–0" for a finished game. */
export function formatEval(position: Pick<PositionEval, "cp" | "mate" | "turn" | "terminal">) {
  if (position.terminal === "checkmate") return position.turn === "white" ? "0–1" : "1–0";
  if (position.terminal === "stalemate" || position.terminal === "insufficient_material") {
    return "½–½";
  }
  if (position.mate !== null) {
    return position.mate < 0 ? `#−${Math.abs(position.mate)}` : `#${position.mate}`;
  }
  if (position.cp === null) return "–";
  const pawns = position.cp / 100;
  if (pawns === 0) return "0.00";
  return `${pawns > 0 ? "+" : "−"}${Math.abs(pawns).toFixed(2)}`;
}

/**
 * One-line verdict for a stored position ("White is better"). Thresholds are
 * display-only wording over the engine's own score; nothing is re-evaluated.
 */
export function describeEval(
  position: Pick<PositionEval, "cp" | "mate" | "turn" | "terminal">,
): string {
  if (position.terminal === "checkmate") {
    return `Checkmate · ${position.turn === "white" ? "Black" : "White"} wins`;
  }
  if (position.terminal) return "Drawn position";
  if (position.mate !== null) {
    const side = position.mate > 0 ? "White" : "Black";
    return `${side} mates in ${Math.abs(position.mate)}`;
  }
  if (position.cp === null) return "No evaluation";
  const abs = Math.abs(position.cp);
  if (abs < 25) return "Equal position";
  const side = position.cp > 0 ? "White" : "Black";
  if (abs < 100) return `${side} is slightly better`;
  if (abs < 300) return `${side} is better`;
  return `${side} is winning`;
}

export const CLASSIFICATION_LABEL: Record<MoveClassification, string> = {
  best: "Best move",
  good: "Good move",
  inaccuracy: "Inaccuracy",
  mistake: "Mistake",
  blunder: "Blunder",
};
