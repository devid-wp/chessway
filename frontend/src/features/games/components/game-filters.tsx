"use client";

import { Search, X } from "lucide-react";
import { useEffect, useState } from "react";

import { SegmentedControl } from "@/components/ui/segmented-control";
import { inputClass } from "@/components/ui/input";
import { cn } from "@/lib/utils";

import type { GameOutcome, TimeClass } from "@/types/api";

import { RESULT_FILTERS, TIME_CLASS_FILTERS, type GameFilters } from "../lib/filters";

/** Result and time-class filters plus a debounced search box. */
export function GameFiltersBar({
  filters,
  onChange,
}: {
  filters: GameFilters;
  onChange: (next: GameFilters) => void;
}) {
  const [query, setQuery] = useState(filters.q);

  // Follow external changes (back/forward navigation).
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setQuery(filters.q);
  }, [filters.q]);

  useEffect(() => {
    if (query === filters.q) return;
    const timer = window.setTimeout(() => onChange({ ...filters, q: query, page: 1 }), 300);
    return () => window.clearTimeout(timer);
  }, [query, filters, onChange]);

  const results = RESULT_FILTERS.map((o) => ({ value: o.value ?? "all", label: o.label }));
  const timeClasses = TIME_CLASS_FILTERS.map((o) => ({ value: o.value ?? "all", label: o.label }));

  return (
    <div className="flex flex-col gap-3">
      <div className="relative">
        <Search
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-subtle-foreground"
        />
        <label htmlFor="game-search" className="sr-only">
          Search games
        </label>
        <input
          id="game-search"
          type="search"
          value={query}
          maxLength={100}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search by opponent, opening or ECO…"
          className={cn(inputClass, "h-11 pr-9 pl-10 [&::-webkit-search-cancel-button]:hidden")}
        />
        {query && (
          <button
            type="button"
            onClick={() => setQuery("")}
            aria-label="Clear search"
            className="absolute top-1/2 right-3 -translate-y-1/2 rounded-sm text-subtle-foreground hover:text-foreground"
          >
            <X aria-hidden className="size-4" />
          </button>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <SegmentedControl
          label="Result"
          options={results}
          value={filters.result ?? "all"}
          onChange={(value) =>
            onChange({
              ...filters,
              result: value === "all" ? undefined : (value as GameOutcome),
              page: 1,
            })
          }
        />
        <SegmentedControl
          label="Time control"
          options={timeClasses}
          value={filters.timeClass ?? "all"}
          onChange={(value) =>
            onChange({
              ...filters,
              timeClass: value === "all" ? undefined : (value as TimeClass),
              page: 1,
            })
          }
        />
      </div>
    </div>
  );
}
