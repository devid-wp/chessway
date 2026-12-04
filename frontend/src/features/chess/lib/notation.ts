import { Chess, DEFAULT_POSITION, validateFen } from "chess.js";

import { chessAt, toPlayedMove } from "./game-record";
import type { GameOutcome, GameRecord } from "./types";

export type ParseResult<T> = { ok: true; value: T } | { ok: false; error: string };

export interface LoadedGame {
  record: GameRecord;
  headers: Record<string, string>;
}

/**
 * Heuristic used by the analysis input to decide how to parse pasted text.
 * A FEN's first field contains "/" between ranks; PGN starts with a tag or a
 * move number. Malformed FENs still count, so they get a FEN error message.
 */
export function looksLikeFen(text: string): boolean {
  const first = text.trim().split(/\s+/)[0] ?? "";
  return (
    first.includes("/") && !first.startsWith("[") && !/^\d+\./.test(first) && first !== "1/2-1/2"
  );
}

function fenError(message: string | undefined): string {
  const detail = (message ?? "unknown error").replace(/^Invalid FEN:\s*/i, "");
  return `Invalid FEN: ${detail.charAt(0).toUpperCase()}${detail.slice(1)}.`;
}

const CASTLING_HOME = {
  w: { king: "e1", k: "h1", q: "a1" },
  b: { king: "e8", k: "h8", q: "a8" },
} as const;

/**
 * chess.js trusts the castling field, so a FEN claiming rights without the
 * king and rook on their home squares would allow castling with a missing
 * rook. Drop any right the position cannot support.
 */
function supportedCastling(chess: Chess): void {
  for (const color of ["w", "b"] as const) {
    const home = CASTLING_HOME[color];
    const king = chess.get(home.king);
    const kingHome = king?.type === "k" && king.color === color;
    const rookOn = (square: "a1" | "h1" | "a8" | "h8") => {
      const piece = chess.get(square);
      return piece?.type === "r" && piece.color === color;
    };
    const rights = chess.getCastlingRights(color);
    chess.setCastlingRights(color, {
      k: rights.k && kingHome && rookOn(home.k),
      q: rights.q && kingHome && rookOn(home.q),
    });
  }
}

export function parseFen(text: string): ParseResult<string> {
  const fen = text.trim().replace(/\s+/g, " ");
  if (!fen) return { ok: false, error: "Enter a FEN string." };
  const check = validateFen(fen);
  if (!check.ok) return { ok: false, error: fenError(check.error) };

  let chess: Chess;
  try {
    chess = new Chess(fen);
  } catch (error) {
    return { ok: false, error: fenError((error as Error).message) };
  }

  // The side that just moved cannot be in check: such a position is unreachable.
  const fields = fen.split(" ");
  fields[1] = fields[1] === "w" ? "b" : "w";
  fields[3] = "-";
  try {
    if (new Chess(fields.join(" ")).inCheck()) {
      return { ok: false, error: "Invalid FEN: The side not to move is in check." };
    }
  } catch {
    // Flipping the turn cannot make an otherwise valid FEN unparsable.
  }

  supportedCastling(chess);
  return { ok: true, value: chess.fen() };
}

/** chess.js reports illegal moves clearly but syntax errors as parser internals. */
function pgnError(message: string | undefined): string {
  if (message && /^Invalid move/i.test(message)) return `Invalid PGN: ${message}.`;
  const near = message?.match(/but "(.+?)" found/)?.[1];
  return near
    ? `Invalid PGN: unexpected "${near}" in the move text. Paste a PGN or a FEN position.`
    : "Invalid PGN: the text could not be read as PGN or FEN.";
}

export function parsePgn(text: string): ParseResult<LoadedGame> {
  const pgn = text.trim();
  if (!pgn) return { ok: false, error: "Paste a PGN to load." };
  const chess = new Chess();
  try {
    chess.loadPgn(pgn);
  } catch (error) {
    return { ok: false, error: pgnError((error as Error).message) };
  }
  const headers = chess.getHeaders();
  const initialFen = headers.FEN ?? DEFAULT_POSITION;
  const moves = chess.history({ verbose: true }).map(toPlayedMove);
  if (moves.length === 0 && !headers.FEN) {
    return { ok: false, error: "Invalid PGN: no moves were found." };
  }
  return { ok: true, value: { record: { initialFen, moves }, headers } };
}

/** Accepts either a FEN or a PGN and returns a game record. */
export function parseGameInput(text: string): ParseResult<LoadedGame> {
  if (looksLikeFen(text)) {
    const fen = parseFen(text);
    return fen.ok
      ? { ok: true, value: { record: { initialFen: fen.value, moves: [] }, headers: {} } }
      : fen;
  }
  return parsePgn(text);
}

function pgnDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(date.getDate())}`;
}

export interface PgnOptions {
  headers?: Record<string, string | undefined>;
  outcome?: GameOutcome | null;
  date?: Date;
}

/**
 * Exports the record as PGN with a Seven Tag Roster. The result comes from
 * `outcome` when the game ended on the board, otherwise from a loaded
 * `Result` header, otherwise "*".
 */
export function exportPgn(record: GameRecord, options: PgnOptions = {}): string {
  const chess = chessAt(record);
  const headers: Record<string, string | undefined> = {
    Event: "Casual game",
    Site: "Chessway",
    Date: options.date ? pgnDate(options.date) : "????.??.??",
    Round: "-",
    White: "White",
    Black: "Black",
    ...options.headers,
    Result: options.outcome?.result ?? options.headers?.Result ?? "*",
  };
  for (const [key, value] of Object.entries(headers)) {
    if (value !== undefined) chess.setHeader(key, value);
  }
  return chess.pgn({ maxWidth: 80 });
}
