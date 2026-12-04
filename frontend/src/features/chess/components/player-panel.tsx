"use client";

import { cn } from "@/lib/utils";

import type { PieceSymbol, PlayerColor } from "../lib/types";
import { CapturedPieces } from "./captured-pieces";
import { GameClock } from "./game-clock";

export function PlayerPanel({
  color,
  name,
  detail,
  toMove,
  captured,
  advantage,
  clockMs,
  clockRunning,
  result,
}: {
  color: PlayerColor;
  name: string;
  detail: string;
  toMove: boolean;
  /** Opponent pieces this player has captured. */
  captured: readonly PieceSymbol[];
  advantage: number;
  clockMs: number | null;
  clockRunning: boolean;
  result?: "win" | "loss" | "draw" | null;
}) {
  return (
    <div
      className={cn(
        "flex items-center justify-between gap-3 rounded-md px-2 py-1.5 transition-colors",
        toMove && "bg-surface",
      )}
    >
      <div className="flex min-w-0 items-center gap-2.5">
        <span
          aria-hidden
          className={cn(
            "relative size-8 shrink-0 rounded-[5px] ring-1 ring-inset",
            color === "white"
              ? "bg-[oklch(0.93_0.005_90)] ring-black/20"
              : "bg-[oklch(0.13_0_0)] ring-white/15",
          )}
        >
          {toMove && (
            <span className="absolute -top-1 -right-1 size-2.5 rounded-full bg-win ring-2 ring-background" />
          )}
        </span>
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-[13px] leading-tight font-medium">
            <span className="truncate">{name}</span>
            {toMove && <span className="sr-only">(to move)</span>}
            {result && (
              <span
                className={cn(
                  "rounded-[3px] px-1 font-mono text-[10px] uppercase",
                  result === "win" && "bg-win/15 text-win",
                  result === "loss" && "bg-loss/15 text-loss",
                  result === "draw" && "bg-draw/15 text-draw",
                )}
              >
                {result}
              </span>
            )}
          </p>
          <div className="mt-0.5 flex items-center gap-2">
            <span className="shrink-0 text-[11px] text-subtle-foreground">{detail}</span>
            <CapturedPieces
              pieces={captured}
              capturedColor={color === "white" ? "b" : "w"}
              advantage={advantage}
            />
          </div>
        </div>
      </div>
      {clockMs !== null && <GameClock ms={clockMs} active={clockRunning} label={name} />}
    </div>
  );
}
