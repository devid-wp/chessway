"use client";

import type { Color, PieceSymbol } from "../lib/types";
import { PieceIcon } from "./piece-icon";

const NAMES: Record<PieceSymbol, string> = {
  p: "pawn",
  n: "knight",
  b: "bishop",
  r: "rook",
  q: "queen",
  k: "king",
};

/** Pieces captured from `capturedColor`, plus the material lead when positive. */
export function CapturedPieces({
  pieces,
  capturedColor,
  advantage,
}: {
  pieces: readonly PieceSymbol[];
  capturedColor: Color;
  advantage: number;
}) {
  const summary = pieces.length
    ? `Captured: ${pieces.map((p) => NAMES[p]).join(", ")}`
    : "No captures";
  return (
    <div className="flex h-5 min-w-0 items-center gap-1.5" aria-label={summary}>
      <span className="flex min-w-0 items-center">
        {pieces.map((piece, index) => (
          <PieceIcon
            key={index}
            color={capturedColor}
            type={piece}
            className="-mr-1.5 block size-[18px] shrink-0 last:mr-0"
          />
        ))}
      </span>
      {advantage > 0 && (
        <span className="font-mono text-[11px] text-muted-foreground tabular">+{advantage}</span>
      )}
    </div>
  );
}
