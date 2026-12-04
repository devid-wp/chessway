import { Chess } from "chess.js";

import { opposite, toPlayerColor } from "./game-record";
import type { GameOutcome, OutcomeReason, PlayerColor } from "./types";

const win = (winner: PlayerColor, reason: OutcomeReason): GameOutcome => ({
  result: winner === "white" ? "1-0" : "0-1",
  reason,
  winner,
});

const draw = (reason: OutcomeReason): GameOutcome => ({ result: "1/2-1/2", reason, winner: null });

/**
 * Outcome decided by the position itself, or null while the game goes on.
 * All rule checks are delegated to chess.js.
 */
export function boardOutcome(chess: Chess): GameOutcome | null {
  if (chess.isCheckmate()) return win(opposite(toPlayerColor(chess.turn())), "checkmate");
  if (chess.isStalemate()) return draw("stalemate");
  if (chess.isInsufficientMaterial()) return draw("insufficient-material");
  if (chess.isThreefoldRepetition()) return draw("threefold-repetition");
  if (chess.isDrawByFiftyMoves()) return draw("fifty-move-rule");
  return null;
}

export const resignationOutcome = (resigning: PlayerColor): GameOutcome =>
  win(opposite(resigning), "resignation");

export const agreedDrawOutcome = (): GameOutcome => draw("agreement");

/**
 * Whether `color` keeps enough material that a checkmate is still possible.
 * chess.js only answers this for the whole board, so this mirrors the usual
 * flag-fall rule: a lone king, or king and one minor piece against a lone
 * king, cannot win on time.
 */
export function canStillMate(fen: string, color: PlayerColor): boolean {
  const placement = fen.split(" ")[0] ?? "";
  const own = [...placement].filter((c) =>
    color === "white" ? /[PNBRQ]/.test(c) : /[pnbrq]/.test(c),
  );
  const other = [...placement].filter((c) =>
    color === "white" ? /[pnbrq]/.test(c) : /[PNBRQ]/.test(c),
  );
  if (own.length === 0) return false;
  if (own.length === 1 && /[nbNB]/.test(own[0] ?? "") && other.length === 0) return false;
  return true;
}

export function timeoutOutcome(flagged: PlayerColor, fen: string): GameOutcome {
  const opponent = opposite(flagged);
  return canStillMate(fen, opponent)
    ? win(opponent, "timeout")
    : draw("timeout-vs-insufficient-material");
}

const REASON_TEXT: Record<OutcomeReason, string> = {
  checkmate: "by checkmate",
  resignation: "by resignation",
  timeout: "on time",
  stalemate: "Stalemate",
  "insufficient-material": "Insufficient material",
  "threefold-repetition": "Threefold repetition",
  "fifty-move-rule": "Fifty-move rule",
  agreement: "Draw by agreement",
  "timeout-vs-insufficient-material": "Time out vs. insufficient material",
};

export function describeOutcome(outcome: GameOutcome): { title: string; detail: string } {
  if (outcome.winner) {
    const name = outcome.winner === "white" ? "White" : "Black";
    return { title: `${name} wins`, detail: `${name} wins ${REASON_TEXT[outcome.reason]}` };
  }
  return { title: "Draw", detail: REASON_TEXT[outcome.reason] };
}
