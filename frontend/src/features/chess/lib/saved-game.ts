import { getTimeControl, type ClockState, type TimeControl } from "./clock";
import { chessAt, createRecord, playMove } from "./game-record";
import { boardOutcome } from "./outcome";
import type { GameRecord, PlayerColor } from "./types";

/**
 * Serialisation for an unfinished local game, so a refresh doesn't lose it.
 * Only moves are stored; they are replayed through chess.js on load, so a
 * tampered or outdated entry is discarded rather than trusted.
 */

export const SAVED_GAME_KEY = "chessway:local-game";
const VERSION = 1;

export interface LocalGameSettings {
  orientation: PlayerColor;
  timeControl: TimeControl["id"];
}

interface SavedGameV1 {
  version: typeof VERSION;
  settings: LocalGameSettings;
  initialFen: string;
  moves: string[];
  clock: { white: number; black: number; active: PlayerColor | null } | null;
}

export interface RestoredGame {
  settings: LocalGameSettings;
  record: GameRecord;
  clock: ClockState | null;
}

export function serializeGame(
  settings: LocalGameSettings,
  record: GameRecord,
  clock: { white: number; black: number; active: PlayerColor | null } | null,
): string {
  const data: SavedGameV1 = {
    version: VERSION,
    settings,
    initialFen: record.initialFen,
    moves: record.moves.map((move) => move.lan),
    clock,
  };
  return JSON.stringify(data);
}

const isColor = (value: unknown): value is PlayerColor => value === "white" || value === "black";

export function deserializeGame(raw: string | null): RestoredGame | null {
  if (!raw) return null;
  let data: Partial<SavedGameV1>;
  try {
    data = JSON.parse(raw) as Partial<SavedGameV1>;
  } catch {
    return null;
  }
  if (data.version !== VERSION || !data.settings || !Array.isArray(data.moves)) return null;
  if (!isColor(data.settings.orientation) || typeof data.initialFen !== "string") return null;

  const control = getTimeControl(String(data.settings.timeControl));
  let record: GameRecord;
  try {
    record = createRecord(data.initialFen);
    chessAt(record); // throws on an invalid FEN
  } catch {
    return null;
  }
  for (const lan of data.moves) {
    if (typeof lan !== "string") return null;
    const result = playMove(record, {
      from: lan.slice(0, 2),
      to: lan.slice(2, 4),
      ...(lan[4] ? { promotion: lan[4] as "q" | "r" | "b" | "n" } : {}),
    });
    if (!result) return null;
    record = result.record;
  }
  // Finished games are never restored.
  if (boardOutcome(chessAt(record))) return null;

  let clock: ClockState | null = null;
  if (control.initialMs !== null) {
    const saved = data.clock;
    const valid =
      saved &&
      Number.isFinite(saved.white) &&
      Number.isFinite(saved.black) &&
      saved.white > 0 &&
      saved.black > 0 &&
      (saved.active === null || isColor(saved.active));
    if (!valid) return null;
    clock = {
      remaining: { white: saved.white, black: saved.black },
      active: saved.active,
      since: null,
      incrementMs: control.incrementMs,
    };
  }

  return {
    settings: { orientation: data.settings.orientation, timeControl: control.id },
    record,
    clock,
  };
}
