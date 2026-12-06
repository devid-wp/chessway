import type { Rating, RatingPool } from "@/types/api";

export const POOL_LABELS: Record<RatingPool, string> = {
  bullet: "Bullet",
  blitz: "Blitz",
  rapid: "Rapid",
  classical: "Classical",
};

export interface RatingDisplay {
  pool: RatingPool;
  label: string;
  /** `null` until the first rated game: an unplayed default is not a rating. */
  value: string | null;
  provisional: boolean;
  games: number;
  /** Accessible summary. */
  description: string;
}

export function describeRating(rating: Rating): RatingDisplay {
  const label = POOL_LABELS[rating.pool];
  const games = rating.rated_games;
  if (games === 0) {
    return {
      pool: rating.pool,
      label,
      value: null,
      provisional: true,
      games,
      description: `${label}: unrated, no rated games yet`,
    };
  }
  const value = `${Math.round(rating.rating)}${rating.provisional ? "?" : ""}`;
  const plural = games === 1 ? "game" : "games";
  return {
    pool: rating.pool,
    label,
    value,
    provisional: rating.provisional,
    games,
    description: `${label}: ${value}${rating.provisional ? " (provisional)" : ""}, ${games} rated ${plural}`,
  };
}
