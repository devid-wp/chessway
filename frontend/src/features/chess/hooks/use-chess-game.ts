"use client";

import { useCallback, useMemo, useState } from "react";

import { chessAt, createRecord, fenAt, playMove } from "../lib/game-record";
import { boardOutcome } from "../lib/outcome";
import type { GameOutcome, GameRecord, MoveInput, PlayedMove } from "../lib/types";

export interface ChessGameState {
  record: GameRecord;
  outcome: GameOutcome | null;
  /** Ply shown on the board; null follows the latest move. */
  viewPly: number | null;
}

const initialState = (record: GameRecord = createRecord()): ChessGameState => ({
  record,
  outcome: null,
  viewPly: null,
});

/**
 * Game state for a live game. chess.js decides legality and board-based
 * endings; this hook adds the outcomes that come from the players
 * (resignation, agreed draws, flag fall) and history browsing.
 */
export function useChessGame() {
  const [state, setState] = useState<ChessGameState>(initialState);
  const { record, outcome, viewPly } = state;

  const livePly = record.moves.length;
  const ply = viewPly ?? livePly;
  const fen = fenAt(record, ply);
  const liveFen = fenAt(record, livePly);
  const lastMove: PlayedMove | null = ply > 0 ? (record.moves[ply - 1] ?? null) : null;

  /** Plays a move on the live position. Returns null if it is illegal or the game is over. */
  const move = useCallback(
    (input: MoveInput): { move: PlayedMove; outcome: GameOutcome | null } | null => {
      if (state.outcome || state.viewPly !== null) return null;
      const result = playMove(state.record, input);
      if (!result) return null;
      const nextOutcome = boardOutcome(chessAt(result.record));
      setState({ record: result.record, outcome: nextOutcome, viewPly: null });
      return { move: result.move, outcome: nextOutcome };
    },
    [state],
  );

  const finish = useCallback((next: GameOutcome) => {
    setState((current) => (current.outcome ? current : { ...current, outcome: next }));
  }, []);

  const reset = useCallback((next?: Partial<ChessGameState>) => {
    setState({ ...initialState(), ...next });
  }, []);

  const view = useCallback((target: number) => {
    setState((current) => ({
      ...current,
      viewPly: target >= current.record.moves.length ? null : Math.max(0, target),
    }));
  }, []);

  const isLive = viewPly === null;
  const derived = useMemo(
    () => ({ livePly, ply, fen, liveFen, lastMove, isLive }),
    [livePly, ply, fen, liveFen, lastMove, isLive],
  );

  return { record, outcome, ...derived, move, finish, reset, view };
}
