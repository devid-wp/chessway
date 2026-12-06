"use client";

import { useEffect, useRef } from "react";

import { AnnotatedSan } from "@/components/chess/move-annotation";
import { cn } from "@/lib/utils";
import type { AnnotationKind } from "@/types/api";

import { toRows, type MoveCell } from "../lib/move-rows";
import type { PlayedMove } from "../lib/types";

const BUTTON =
  "h-8 truncate rounded-md px-2 text-left font-mono text-[13px] transition-colors disabled:cursor-default focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring";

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
  annotations,
  onlyPlies,
  className,
}: {
  moves: readonly PlayedMove[];
  initialFen: string;
  ply: number;
  onSelect?: (ply: number) => void;
  emptyMessage?: string;
  /** Annotation per ply, shown right after the move (`Nf3!`). */
  annotations?: Readonly<Record<number, AnnotationKind>>;
  /**
   * When set, only these plies are listed (a filter by annotation). Each entry still
   * selects its own position, so the board always matches the move that was clicked.
   */
  onlyPlies?: readonly number[];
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

  const button = (cell: MoveCell, prefix?: string) => (
    <button
      type="button"
      disabled={!onSelect}
      onClick={() => onSelect?.(cell.ply)}
      aria-current={cell.ply === ply ? "step" : undefined}
      className={cn(
        BUTTON,
        prefix && "w-full",
        cell.ply === ply
          ? "bg-surface-raised text-foreground ring-1 ring-border-strong"
          : "text-muted-foreground enabled:hover:bg-surface-raised enabled:hover:text-foreground",
        annotations?.[cell.ply] === "brilliant" && cell.ply !== ply && "text-foreground",
      )}
    >
      {prefix && <span className="mr-1.5 text-subtle-foreground tabular">{prefix}</span>}
      <AnnotatedSan san={cell.san} kind={annotations?.[cell.ply]} />
    </button>
  );

  if (onlyPlies) {
    const byPly = new Map<number, { cell: MoveCell; label: string }>();
    for (const row of rows) {
      if (row.white) byPly.set(row.white.ply, { cell: row.white, label: `${row.number}.` });
      if (row.black) byPly.set(row.black.ply, { cell: row.black, label: `${row.number}…` });
    }
    const entries = onlyPlies.flatMap((p) => byPly.get(p) ?? []);
    if (entries.length === 0) {
      return (
        <p className={cn("px-4 py-6 text-center text-xs text-subtle-foreground", className)}>
          No moves match this filter.
        </p>
      );
    }
    return (
      <ol ref={listRef} aria-label="Filtered moves" className={cn("overflow-y-auto", className)}>
        {entries.map(({ cell, label }) => (
          <li key={cell.ply} className="border-b border-border/60 px-2 last:border-b-0">
            {button(cell, label)}
          </li>
        ))}
      </ol>
    );
  }

  const slot = (cell: MoveCell | undefined, placeholder: string) =>
    cell ? (
      button(cell)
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
          className="grid grid-cols-[2.5rem_1fr_1fr] items-center gap-1 border-b border-border/60 px-2 last:border-b-0"
        >
          <span className="pl-2 font-mono text-xs text-subtle-foreground tabular">
            {row.number}.
          </span>
          {slot(row.white, "…")}
          {slot(row.black, "")}
        </li>
      ))}
    </ol>
  );
}
