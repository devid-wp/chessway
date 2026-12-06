import type { GameSummary } from "@/types/api";

import { GameRow } from "./game-row";

/** Imported games, newest first, as a divided list. Each row opens the game review. */
export function GamesTable({ games }: { games: readonly GameSummary[] }) {
  return (
    <ul className="divide-y">
      {games.map((game) => (
        <li key={game.id}>
          <GameRow game={game} />
        </li>
      ))}
    </ul>
  );
}
