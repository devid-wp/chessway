import { Chess, DEFAULT_POSITION, type Move } from "chess.js";

import type {
  Color,
  GameRecord,
  MoveInput,
  PieceSymbol,
  PlayedMove,
  PlayerColor,
  Square,
} from "./types";

export { DEFAULT_POSITION };

export const toPlayerColor = (color: Color): PlayerColor => (color === "w" ? "white" : "black");
export const toColor = (color: PlayerColor): Color => (color === "white" ? "w" : "b");
export const opposite = (color: PlayerColor): PlayerColor =>
  color === "white" ? "black" : "white";

export function toPlayedMove(move: Move): PlayedMove {
  return {
    san: move.san,
    lan: move.lan,
    from: move.from,
    to: move.to,
    color: move.color,
    piece: move.piece,
    ...(move.captured ? { captured: move.captured } : {}),
    ...(move.promotion ? { promotion: move.promotion } : {}),
    before: move.before,
    after: move.after,
  };
}

export function createRecord(initialFen: string = DEFAULT_POSITION): GameRecord {
  return { initialFen, moves: [] };
}

/** FEN of the position after `ply` half-moves (0 = starting position). */
export function fenAt(record: GameRecord, ply: number): string {
  if (ply <= 0) return record.initialFen;
  return record.moves[Math.min(ply, record.moves.length) - 1]?.after ?? record.initialFen;
}

/**
 * A chess.js instance replayed to `ply`. Replaying (rather than loading the
 * FEN) keeps the position history, which threefold repetition depends on.
 */
export function chessAt(record: GameRecord, ply: number = record.moves.length): Chess {
  const chess = new Chess(record.initialFen);
  for (const move of record.moves.slice(0, Math.max(0, ply))) {
    chess.move(move.lan);
  }
  return chess;
}

/**
 * Plays `input` at `ply`. Moves after `ply` are discarded, which is how the
 * analysis board turns a historical position into a new line.
 * Returns null when chess.js rejects the move as illegal.
 */
export function playMove(
  record: GameRecord,
  input: MoveInput,
  ply: number = record.moves.length,
): { record: GameRecord; move: PlayedMove } | null {
  const chess = chessAt(record, ply);
  let move: Move;
  try {
    move = chess.move(input);
  } catch {
    return null;
  }
  const played = toPlayedMove(move);
  return {
    record: { initialFen: record.initialFen, moves: [...record.moves.slice(0, ply), played] },
    move: played,
  };
}

export function legalMovesFrom(fen: string, square: string): Move[] {
  try {
    return new Chess(fen).moves({ square: square as Square, verbose: true });
  } catch {
    return [];
  }
}

/** True when moving from `from` to `to` is a legal pawn promotion. */
export function isPromotionMove(fen: string, from: string, to: string): boolean {
  return legalMovesFrom(fen, from).some((move) => move.to === to && move.isPromotion());
}

export function sideToMove(fen: string): PlayerColor {
  return fen.split(" ")[1] === "b" ? "black" : "white";
}

/** Square of the side-to-move's king when it is in check. */
export function checkedKingSquare(fen: string): Square | null {
  const chess = new Chess(fen);
  if (!chess.inCheck()) return null;
  return chess.findPiece({ type: "k", color: chess.turn() })[0] ?? null;
}

const PIECE_VALUES: Record<PieceSymbol, number> = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const CAPTURE_ORDER: Record<PieceSymbol, number> = { q: 0, r: 1, b: 2, n: 3, p: 4, k: 5 };

/** Pieces each side has captured, most valuable first. */
export function capturedPieces(moves: readonly PlayedMove[]): Record<PlayerColor, PieceSymbol[]> {
  const result: Record<PlayerColor, PieceSymbol[]> = { white: [], black: [] };
  for (const move of moves) {
    if (move.captured) result[toPlayerColor(move.color)].push(move.captured);
  }
  for (const list of Object.values(result)) {
    list.sort((a, b) => CAPTURE_ORDER[a] - CAPTURE_ORDER[b]);
  }
  return result;
}

/** Material balance from White's point of view, counted from the board (handles promotions). */
export function materialBalance(fen: string): number {
  const placement = fen.split(" ")[0] ?? "";
  let balance = 0;
  for (const char of placement) {
    const type = char.toLowerCase() as PieceSymbol;
    if (!(type in PIECE_VALUES)) continue;
    balance += char === type ? -PIECE_VALUES[type] : PIECE_VALUES[type];
  }
  return balance;
}
