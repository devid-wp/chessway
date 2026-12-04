"use client";

import { defaultPieces } from "react-chessboard";

import type { Color, PieceSymbol } from "../lib/types";

/** A single SVG piece from the board's piece set, for use outside the board. */
export function PieceIcon({
  color,
  type,
  className,
}: {
  color: Color;
  type: PieceSymbol;
  className?: string;
}) {
  const render = defaultPieces[`${color}${type.toUpperCase()}`];
  return (
    <span aria-hidden className={className}>
      {render?.()}
    </span>
  );
}
