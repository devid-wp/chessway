import type { GameOutcome, GameSummary, Rating } from "@/types/api";

export interface ResultTally {
  win: number;
  draw: number;
  loss: number;
  total: number;
}

/** Win / draw / loss counts of the given games. Pure: no data is invented. */
export function tally(games: readonly Pick<GameSummary, "result">[]): ResultTally {
  const record: ResultTally = { win: 0, draw: 0, loss: 0, total: games.length };
  for (const game of games) record[game.result satisfies GameOutcome] += 1;
  return record;
}

/** Win rate in percent, or `null` when there are no games. */
export function winRate(record: ResultTally): number | null {
  return record.total === 0 ? null : (record.win / record.total) * 100;
}

/** The rating pool the user plays most (ties: higher rating); `null` without rated games. */
export function mainRating(ratings: readonly Rating[]): Rating | null {
  const played = ratings.filter((rating) => rating.rated_games > 0);
  if (played.length === 0) return null;
  return played.reduce((best, rating) =>
    rating.rated_games > best.rated_games ||
    (rating.rated_games === best.rated_games && rating.rating > best.rating)
      ? rating
      : best,
  );
}
