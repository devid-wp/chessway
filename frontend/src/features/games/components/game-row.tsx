import { ChevronRight } from "lucide-react";
import Link from "next/link";

import { ResultBadge } from "@/components/chess/result-badge";
import { cn } from "@/lib/utils";
import type { GameSummary } from "@/types/api";

import { capitalize, formatGameDate } from "../lib/format";

function ColorChip({ color }: { color: "white" | "black" }) {
  return (
    <span
      role="img"
      aria-label={`You played ${color}`}
      title={`You played ${color}`}
      className={cn(
        "inline-block size-3 shrink-0 rounded-[3px] ring-1 ring-inset",
        color === "white" ? "bg-foreground ring-black/20" : "bg-background ring-white/30",
      )}
    />
  );
}

/** One imported game: result, opponent, opening, time control and date. Opens the review. */
export function GameRow({ game, href }: { game: GameSummary; href?: string }) {
  return (
    <Link
      href={href ?? `/games/${game.id}`}
      aria-label={`${capitalize(game.result)} against ${game.opponent_username}, ${formatGameDate(game.ended_at)}. Open review`}
      className="group flex items-center gap-4 px-5 py-3.5 transition-colors outline-none hover:bg-surface-raised focus-visible:bg-surface-raised focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
    >
      <ResultBadge result={game.result} />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <p className="flex min-w-0 items-center gap-2">
          <ColorChip color={game.user_color} />
          <span className="truncate text-[15px] font-medium">{game.opponent_username}</span>
          {game.opponent_rating !== null && (
            <span className="font-mono text-[13px] text-muted-foreground tabular">
              ({game.opponent_rating})
            </span>
          )}
        </p>
        <p className="flex min-w-0 flex-wrap items-center gap-x-2 text-[13px] text-muted-foreground">
          <span className="truncate" title={game.opening_name ?? undefined}>
            {game.opening_name ?? "Unknown opening"}
          </span>
          <span aria-hidden>·</span>
          <span className="whitespace-nowrap">
            {game.time_control_label} {capitalize(game.time_class)}
            {!game.rated && " · casual"}
          </span>
          <span aria-hidden>·</span>
          <span className="whitespace-nowrap">{formatGameDate(game.ended_at)}</span>
        </p>
      </div>
      <ChevronRight
        aria-hidden
        className="size-4 shrink-0 text-subtle-foreground transition-colors group-hover:text-foreground"
      />
    </Link>
  );
}
