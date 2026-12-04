import type { Color, PieceSymbol, Square } from "chess.js";

export type { Color, PieceSymbol, Square };

export type PlayerColor = "white" | "black";
export type PromotionPiece = "q" | "r" | "b" | "n";

export interface MoveInput {
  from: string;
  to: string;
  promotion?: PromotionPiece;
}

/** A played move, reduced to plain data so it can be stored and serialised. */
export interface PlayedMove {
  san: string;
  lan: string;
  from: Square;
  to: Square;
  color: Color;
  piece: PieceSymbol;
  captured?: PieceSymbol;
  promotion?: PieceSymbol;
  /** FEN before and after the move. */
  before: string;
  after: string;
}

/** A game is its starting position plus the moves played from it. */
export interface GameRecord {
  initialFen: string;
  moves: readonly PlayedMove[];
}

export type GameResult = "1-0" | "0-1" | "1/2-1/2";

export type OutcomeReason =
  | "checkmate"
  | "resignation"
  | "timeout"
  | "stalemate"
  | "insufficient-material"
  | "threefold-repetition"
  | "fifty-move-rule"
  | "agreement"
  | "timeout-vs-insufficient-material";

export interface GameOutcome {
  result: GameResult;
  reason: OutcomeReason;
  winner: PlayerColor | null;
}
