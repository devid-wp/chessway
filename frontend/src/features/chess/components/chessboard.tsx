"use client";

import { useId, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { Chessboard as BoardView, type PieceDropHandlerArgs } from "react-chessboard";

import { cn } from "@/lib/utils";

import { useBoardPreferences } from "../hooks/use-board-preferences";
import { getBoardTheme } from "../lib/board-themes";
import { checkedKingSquare, isPromotionMove, legalMovesFrom, sideToMove } from "../lib/game-record";
import type { MoveInput, PlayerColor, PromotionPiece } from "../lib/types";
import { PromotionDialog } from "./promotion-dialog";

const LAST_MOVE = "linear-gradient(oklch(0.88 0.16 105 / 0.42), oklch(0.88 0.16 105 / 0.42))";
const SELECTED = "linear-gradient(oklch(0.78 0.15 150 / 0.55), oklch(0.78 0.15 150 / 0.55))";
const TARGET_DOT = "radial-gradient(circle, oklch(0.16 0.02 160 / 0.38) 0 16%, transparent 17%)";
const TARGET_CAPTURE =
  "radial-gradient(circle, transparent 0 64%, oklch(0.16 0.02 160 / 0.38) 65% 78%, transparent 79%)";
const CHECK =
  "radial-gradient(circle, oklch(0.68 0.24 27 / 0.95) 0%, oklch(0.62 0.22 27 / 0.55) 38%, transparent 72%)";

interface ChessboardProps {
  fen: string;
  orientation: PlayerColor;
  /** Called with a legal-looking move; return true if it was played. Omit for a read-only board. */
  onMove?: (move: MoveInput) => boolean;
  lastMove?: { from: string; to: string } | null;
  label: string;
  /** Rendered over the board, e.g. an empty-state message. */
  overlay?: ReactNode;
  className?: string;
}

/**
 * Interactive board: drag-and-drop and click-to-move, legal-target hints,
 * last-move and check highlighting, and a promotion picker. Rules come from
 * chess.js through `lib/game-record`; this component never decides legality.
 */
export function Chessboard({
  fen,
  orientation,
  onMove,
  lastMove,
  label,
  overlay,
  className,
}: ChessboardProps) {
  const boardId = useId().replace(/[^a-zA-Z0-9]/g, "");
  const [preferences] = useBoardPreferences();
  const theme = getBoardTheme(preferences.theme);
  const interactive = Boolean(onMove);
  const turn = sideToMove(fen) === "white" ? "w" : "b";

  // Selection and pending promotion belong to one position; a new FEN resets them.
  const [selection, setSelection] = useState<{ fen: string; square: string } | null>(null);
  const [promotion, setPromotion] = useState<{ fen: string; from: string; to: string } | null>(
    null,
  );
  const selected = selection?.fen === fen ? selection.square : null;
  const pendingPromotion = promotion?.fen === fen ? promotion : null;

  const targets = useMemo(() => (selected ? legalMovesFrom(fen, selected) : []), [fen, selected]);
  const checkSquare = useMemo(() => checkedKingSquare(fen), [fen]);

  function attempt(from: string, to: string): boolean {
    if (!onMove || from === to) return false;
    if (isPromotionMove(fen, from, to)) {
      setPromotion({ fen, from, to });
      return false;
    }
    return onMove({ from, to });
  }

  function choosePromotion(piece: PromotionPiece) {
    if (!pendingPromotion || !onMove) return;
    setPromotion(null);
    onMove({ from: pendingPromotion.from, to: pendingPromotion.to, promotion: piece });
  }

  const squareStyles = useMemo(() => {
    const layers: Record<string, string[]> = {};
    const add = (square: string, layer: string) => (layers[square] ??= []).push(layer);
    // Earlier layers paint on top.
    if (checkSquare) add(checkSquare, CHECK);
    // Promotions yield one legal move per piece for the same square; mark it once.
    const seen = new Set<string>();
    for (const move of targets) {
      if (seen.has(move.to)) continue;
      seen.add(move.to);
      add(move.to, move.captured ? TARGET_CAPTURE : TARGET_DOT);
    }
    if (selected) add(selected, SELECTED);
    if (lastMove) {
      add(lastMove.from, LAST_MOVE);
      add(lastMove.to, LAST_MOVE);
    }
    const styles: Record<string, CSSProperties> = {};
    for (const [square, list] of Object.entries(layers)) {
      styles[square] = { backgroundImage: list.join(", ") };
    }
    return styles;
  }, [checkSquare, targets, selected, lastMove]);

  const notation: CSSProperties = {
    fontFamily: "var(--font-geist-mono), monospace",
    fontWeight: 600,
    fontSize: "clamp(8px, 2.3cqi, 12px)",
  };

  return (
    <div
      className={cn(
        "[container-type:inline-size] relative aspect-square w-full touch-none overflow-hidden rounded-md shadow-[0_1px_0_oklch(1_0_0/6%),0_24px_48px_-24px_oklch(0_0_0/70%)] ring-1 ring-black/40 select-none",
        className,
      )}
      role="group"
      aria-label={label}
    >
      <BoardView
        options={{
          id: boardId,
          position: fen,
          boardOrientation: orientation,
          showNotation: preferences.coordinates,
          showAnimations: true,
          animationDurationInMs: 160,
          allowDragging: interactive,
          allowDragOffBoard: false,
          allowDrawingArrows: true,
          clearArrowsOnPositionChange: true,
          darkSquareStyle: { backgroundColor: theme.dark },
          lightSquareStyle: { backgroundColor: theme.light },
          darkSquareNotationStyle: { color: theme.light },
          lightSquareNotationStyle: { color: theme.dark },
          alphaNotationStyle: { ...notation, bottom: "2%", right: "5%" },
          numericNotationStyle: { ...notation, top: "3%", left: "4%" },
          dropSquareStyle: { boxShadow: "inset 0 0 0 3px oklch(0.95 0.02 120 / 0.75)" },
          draggingPieceStyle: { transform: "scale(1.15)", cursor: "grabbing" },
          squareStyles,
          canDragPiece: ({ piece }) => interactive && piece.pieceType.startsWith(turn),
          onPieceDrag: ({ square }) => {
            if (square) setSelection({ fen, square });
          },
          onPieceDrop: ({ sourceSquare, targetSquare }: PieceDropHandlerArgs) => {
            setSelection(null);
            if (!targetSquare) return false;
            return attempt(sourceSquare, targetSquare);
          },
          onSquareClick: ({ piece, square }) => {
            if (!interactive) return;
            if (selected && targets.some((move) => move.to === square)) {
              setSelection(null);
              attempt(selected, square);
              return;
            }
            if (piece?.pieceType.startsWith(turn) && square !== selected) {
              setSelection({ fen, square });
              return;
            }
            setSelection(null);
          },
        }}
      />
      {pendingPromotion && (
        <PromotionDialog
          color={turn}
          onSelect={choosePromotion}
          onCancel={() => setPromotion(null)}
        />
      )}
      {overlay && !pendingPromotion && (
        <div className="absolute inset-0 z-10 flex items-center justify-center bg-background/70 p-6 backdrop-blur-[2px]">
          {overlay}
        </div>
      )}
    </div>
  );
}
