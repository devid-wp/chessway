import type { AnnotationKind, MoveInsights } from "@/types/api";

/** Share of analysed games, e.g. for "2 of 3 games needed". Never above 100. */
export function readiness(insights: Pick<MoveInsights, "analyzed_games" | "min_games">): number {
  if (insights.min_games <= 0) return 100;
  return Math.min(100, Math.round((insights.analyzed_games / insights.min_games) * 100));
}

/** Errors per 100 of the player's analysed moves, or null when there are none to divide by. */
export function errorRate(
  insights: Pick<MoveInsights, "counts" | "moves_analyzed">,
): number | null {
  if (!insights.counts || !insights.moves_analyzed) return null;
  const errors = insights.counts.dubious + insights.counts.mistake + insights.counts.blunder;
  return Math.round((errors / insights.moves_analyzed) * 1000) / 10;
}

/** Bar width (0-100) of a category relative to the most frequent one. */
export function relativeShare(errors: number, max: number): number {
  return max <= 0 ? 0 : Math.max(4, Math.round((errors / max) * 100));
}

/** Kinds worth a tile, in display order, keeping zero counts so the grid doesn't jump around. */
export const TILE_KINDS: readonly AnnotationKind[] = [
  "brilliant",
  "good",
  "interesting",
  "dubious",
  "mistake",
  "blunder",
];
