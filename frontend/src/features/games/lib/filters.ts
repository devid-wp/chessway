import type { GameOutcome, TimeClass } from "@/types/api";

export const RESULT_FILTERS = [
  { value: undefined, label: "All games" },
  { value: "win", label: "Wins" },
  { value: "draw", label: "Draws" },
  { value: "loss", label: "Losses" },
] as const satisfies readonly { value: GameOutcome | undefined; label: string }[];

export const TIME_CLASS_FILTERS = [
  { value: undefined, label: "Any pace" },
  { value: "bullet", label: "Bullet" },
  { value: "blitz", label: "Blitz" },
  { value: "rapid", label: "Rapid" },
  { value: "daily", label: "Daily" },
] as const satisfies readonly { value: TimeClass | undefined; label: string }[];

export interface GameFilters {
  result?: GameOutcome;
  timeClass?: TimeClass;
  q: string;
  page: number;
}

const RESULTS = new Set<string>(["win", "draw", "loss"]);
const TIME_CLASSES = new Set<string>(["bullet", "blitz", "rapid", "daily"]);

/** Filters from the URL (`?result=win&time=blitz&q=sicilian&page=2`); unknown values are ignored. */
export function parseFilters(params: URLSearchParams): GameFilters {
  const result = params.get("result") ?? "";
  const time = params.get("time") ?? "";
  const page = Number.parseInt(params.get("page") ?? "1", 10);
  return {
    result: RESULTS.has(result) ? (result as GameOutcome) : undefined,
    timeClass: TIME_CLASSES.has(time) ? (time as TimeClass) : undefined,
    q: (params.get("q") ?? "").slice(0, 100),
    page: Number.isFinite(page) && page >= 1 ? Math.min(page, 10_000) : 1,
  };
}

export function filtersToParams(filters: GameFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.result) params.set("result", filters.result);
  if (filters.timeClass) params.set("time", filters.timeClass);
  if (filters.q.trim()) params.set("q", filters.q.trim());
  if (filters.page > 1) params.set("page", String(filters.page));
  return params;
}

export function isFiltered(filters: GameFilters): boolean {
  return Boolean(filters.result || filters.timeClass || filters.q.trim());
}
