"use client";

import { useEffect, useRef } from "react";

import type { Color, PromotionPiece } from "../lib/types";
import { PieceIcon } from "./piece-icon";

const CHOICES: readonly { piece: PromotionPiece; name: string }[] = [
  { piece: "q", name: "Queen" },
  { piece: "r", name: "Rook" },
  { piece: "b", name: "Bishop" },
  { piece: "n", name: "Knight" },
];

/** Piece picker shown over the board while a promotion is pending. */
export function PromotionDialog({
  color,
  onSelect,
  onCancel,
}: {
  color: Color;
  onSelect: (piece: PromotionPiece) => void;
  onCancel: () => void;
}) {
  const firstButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    firstButton.current?.focus();
  }, []);

  return (
    <div
      className="absolute inset-0 z-20 flex items-center justify-center bg-black/55 backdrop-blur-[1px]"
      onClick={onCancel}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="promotion-title"
        className="flex flex-col items-center gap-3 rounded-lg border bg-popover p-4 shadow-2xl"
        onClick={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          if (event.key === "Escape") onCancel();
        }}
      >
        <p id="promotion-title" className="text-sm font-semibold">
          Promote pawn to
        </p>
        <div className="grid grid-cols-4 gap-2">
          {CHOICES.map((choice, index) => (
            <button
              key={choice.piece}
              ref={index === 0 ? firstButton : undefined}
              type="button"
              onClick={() => onSelect(choice.piece)}
              aria-label={choice.name}
              title={choice.name}
              className="grid size-14 place-items-center rounded-md bg-surface-raised ring-1 ring-border transition-colors ring-inset hover:bg-primary/25 hover:ring-primary/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring sm:size-16"
            >
              <PieceIcon color={color} type={choice.piece} className="size-11 sm:size-12" />
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={onCancel}
          className="rounded text-xs text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
