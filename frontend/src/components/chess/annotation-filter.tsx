"use client";

import { cn } from "@/lib/utils";
import {
  ANNOTATIONS,
  ANNOTATION_ORDER,
  isFiltering,
  toggleKind,
  type MoveFilter,
  NO_FILTER,
} from "@/features/chess/lib/move-annotations";
import type { AnnotationCounts } from "@/types/api";

/**
 * Legend and filter in one: a chip per annotation with how many moves carry it. Pressing
 * chips narrows the move list to those annotations; "My moves" keeps only the player's.
 */
export function AnnotationFilter({
  filter,
  onChange,
  counts,
}: {
  filter: MoveFilter;
  onChange: (filter: MoveFilter) => void;
  /** Counts for the moves currently in scope (both sides, or the player's). */
  counts: AnnotationCounts;
}) {
  return (
    <div className="flex flex-col gap-2.5">
      <ul aria-label="Filter moves by annotation" className="flex flex-wrap gap-1.5">
        {ANNOTATION_ORDER.map((kind) => {
          const style = ANNOTATIONS[kind];
          const pressed = filter.kinds.has(kind);
          const count = counts[kind];
          return (
            <li key={kind}>
              <button
                type="button"
                aria-pressed={pressed}
                disabled={count === 0 && !pressed}
                onClick={() => onChange(toggleKind(filter, kind))}
                title={`${style.label}: ${style.description}`}
                className={cn(
                  "inline-flex h-7 items-center gap-1.5 rounded-md px-2 text-xs ring-1 transition-colors ring-inset",
                  "focus-visible:outline-2 focus-visible:outline-ring disabled:cursor-default disabled:opacity-40",
                  pressed
                    ? cn(style.chip, "text-foreground")
                    : "bg-transparent text-muted-foreground ring-border enabled:hover:bg-surface-raised",
                )}
              >
                <span className={cn("font-mono font-semibold", style.text)}>{style.symbol}</span>
                <span className="sr-only">{style.label}</span>
                <span className="tabular">{count}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <div className="flex items-center gap-3 text-[13px]">
        <label className="inline-flex cursor-pointer items-center gap-2 text-muted-foreground">
          <input
            type="checkbox"
            checked={filter.side === "mine"}
            onChange={(event) =>
              onChange({ ...filter, side: event.target.checked ? "mine" : "all" })
            }
            className="size-3.5 accent-foreground"
          />
          My moves only
        </label>
        {isFiltering(filter) && (
          <button
            type="button"
            onClick={() => onChange(NO_FILTER)}
            className="text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
          >
            Clear filter
          </button>
        )}
      </div>
    </div>
  );
}
