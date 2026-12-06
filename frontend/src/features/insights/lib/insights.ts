import { tally, winRate, type ResultTally } from "@/features/dashboard/lib/stats";
import type { GameSummary } from "@/types/api";

export type Range = "30d" | "90d" | "all";

export const RANGE_OPTIONS = [
  { value: "30d", label: "Last 30 days" },
  { value: "90d", label: "90 days" },
  { value: "all", label: "All time" },
] as const satisfies readonly { value: Range; label: string }[];

const DAY_MS = 24 * 3600 * 1000;

export function filterByRange<T extends Pick<GameSummary, "ended_at">>(
  games: readonly T[],
  range: Range,
  now: number = Date.now(),
): T[] {
  if (range === "all") return [...games];
  const since = now - (range === "30d" ? 30 : 90) * DAY_MS;
  return games.filter((game) => new Date(game.ended_at).getTime() >= since);
}

export interface Group extends ResultTally {
  key: string;
  /** Win rate in percent (always defined: a group has at least one game). */
  rate: number;
}

function group(key: string, games: readonly GameSummary[]): Group {
  const record = tally(games);
  return { key, ...record, rate: winRate(record) ?? 0 };
}

/** Games grouped by `keyOf` (games with a `null` key are skipped), most played first. */
export function groupBy(
  games: readonly GameSummary[],
  keyOf: (game: GameSummary) => string | null,
): Group[] {
  const buckets = new Map<string, GameSummary[]>();
  for (const game of games) {
    const key = keyOf(game);
    if (key === null) continue;
    const bucket = buckets.get(key);
    if (bucket) bucket.push(game);
    else buckets.set(key, [game]);
  }
  return [...buckets.entries()]
    .map(([key, bucket]) => group(key, bucket))
    .sort((a, b) => b.total - a.total || a.key.localeCompare(b.key));
}

/** Openings per colour played ("Sicilian Defense" as Black is distinct from as White). */
export function openingGroups(games: readonly GameSummary[]): Group[] {
  return groupBy(games, (game) =>
    game.opening_name ? `${game.opening_name}\u0000${game.user_color}` : null,
  );
}

export function splitOpeningKey(key: string): { name: string; color: "white" | "black" } {
  const [name = "", color = "white"] = key.split("\u0000");
  return { name, color: color === "black" ? "black" : "white" };
}
