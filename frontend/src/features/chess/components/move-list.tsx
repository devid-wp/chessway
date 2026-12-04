"use client";

import { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

import type { PlayedMove } from "../lib/types";

interface Row {
  number: number;
  white?: { san: string; ply: number };
  black?: { san: string; ply: number };
}

/** Groups moves into numbered rows, honouring a start position with Black to move. */
function toRows(moves: readonly PlayedMove[], initialFen: string): Row[] {
  const fields = initialFen.split(" ");
  let number = Number(fields[5]) || 1;
  const rows: Row[] = [];
  let current: Row | null = null;
  moves.forEach((move, index) => {
    const entry = { san: move.san, ply: index + 1 };
    if (move.color === "w") {
      current = { number, white: entry };
      rows.push(current);
    } else {
      if (!current || current.black) {
        current = { number };
        rows.push(current);
      }
      current.black = entry;
      number += 1;
      current = null;
    }
  });
  return rows;
}

/**
 * SAN move list. Clicking a move shows that position. `ply` is the number of
 * half-moves applied to the position currently on the board.
 */
export function MoveList({
  moves,
  initialFen,
  ply,
  onSelect,
  emptyMessage = "No moves yet",
  className,
}: {
  moves: readonly PlayedMove[];
  initialFen: string;
  ply: number;
  onSelect?: (ply: number) => void;
  emptyMessage?: string;
  className?: string;
}) {
  const listRef = useRef<HTMLOListElement>(null);
  const rows = toRows(moves, initialFen);

  useEffect(() => {
    const active = listRef.current?.querySelector<HTMLElement>("[aria-current='step']");
    active?.scrollIntoView({ block: "nearest" });
  }, [ply, moves.length]);

  if (moves.length === 0) {
    return (
      <p className={cn("px-4 py-6 text-center text-xs text-subtle-foreground", className)}>
        {emptyMessage}
      </p>
    );
  }

  const cell = (entry: Row["white"], placeholder: string) =>
    entry ? (
      <button
        type="button"
        disabled={!onSelect}
        onClick={() => onSelect?.(entry.ply)}
        aria-current={entry.ply === ply ? "step" : undefined}
        className={cn(
          "h-7 truncate rounded-[4px] px-2 text-left font-mono text-[13px] transition-colors disabled:cursor-default",
          "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
          entry.ply === ply
            ? "bg-primary/25 text-foreground"
            : "text-muted-foreground enabled:hover:bg-surface-raised enabled:hover:text-foreground",
        )}
      >
        {entry.san}
      </button>
    ) : (
      <span className="h-7 px-2 font-mono text-[13px] leading-7 text-subtle-foreground">
        {placeholder}
      </span>
    );

  return (
    <ol ref={listRef} aria-label="Moves" className={cn("overflow-y-auto", className)}>
      {rows.map((row, index) => (
        <li
          key={`${row.number}-${index}`}
          className="grid grid-cols-[2.5rem_1fr_1fr] items-center gap-1 px-2 odd:bg-background/30"
        >
          <span className="pl-2 font-mono text-xs text-subtle-foreground tabular">
            {row.number}.
          </span>
          {cell(row.white, "…")}
          {cell(row.black, "")}
        </li>
      ))}
    </ol>
  );
}
