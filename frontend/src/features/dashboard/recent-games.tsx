import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { RatingDelta, ResultBadge } from "@/components/chess/result-badge";
import { DemoBadge } from "@/components/page/demo-badge";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import type { DemoGame } from "@/demo/dashboard";
import { cn } from "@/lib/utils";

function ColorChip({ color }: { color: DemoGame["color"] }) {
  return (
    <span
      title={`Played as ${color}`}
      className={cn(
        "size-2.5 shrink-0 rounded-[2px] ring-1",
        color === "white"
          ? "bg-[oklch(0.95_0.005_90)] ring-black/30"
          : "bg-[oklch(0.12_0_0)] ring-white/25",
      )}
    >
      <span className="sr-only">Played as {color}</span>
    </span>
  );
}

export function RecentGames({ games }: { games: readonly DemoGame[] }) {
  return (
    <Panel aria-labelledby="recent-games-title" className="flex flex-col">
      <SectionHeader
        id="recent-games-title"
        title="Recent games"
        description="Your last five rated games"
        action={<DemoBadge />}
        className="px-4 pt-4 pb-3"
      />

      {/* Column labels (desktop only); rows reflow into two lines on small screens. */}
      <div
        aria-hidden
        className="hidden grid-cols-[24px_minmax(0,1fr)_96px_80px_48px] gap-4 border-y bg-background/40 px-4 py-2 font-mono text-[10px] tracking-[0.1em] text-subtle-foreground uppercase sm:grid"
      >
        <span />
        <span>Opponent</span>
        <span>Time control</span>
        <span>Date</span>
        <span className="text-right">Δ</span>
      </div>

      <ul className="divide-y border-t sm:border-t-0">
        {games.map((game) => (
          <li
            key={game.id}
            className="grid grid-cols-[24px_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5 px-4 py-3 transition-colors hover:bg-surface-raised/50 sm:grid-cols-[24px_minmax(0,1fr)_96px_80px_48px] sm:gap-4"
          >
            <ResultBadge result={game.result} className="row-span-2 sm:row-span-1" />
            <div className="flex min-w-0 flex-col">
              <span className="flex min-w-0 items-center gap-2">
                <ColorChip color={game.color} />
                <span className="truncate text-[13px] font-medium">{game.opponent.name}</span>
                <span className="font-mono text-xs text-subtle-foreground tabular">
                  {game.opponent.rating}
                </span>
              </span>
              <span className="truncate text-xs text-muted-foreground">{game.opening}</span>
            </div>
            <span className="hidden text-xs text-muted-foreground sm:block">
              <span className="font-mono text-foreground tabular">{game.timeControl.label}</span> ·{" "}
              {game.timeControl.category}
            </span>
            <span className="hidden text-xs text-muted-foreground sm:block">{game.date}</span>
            <RatingDelta value={game.ratingChange} className="text-right" />
            {/* Mobile-only secondary line. */}
            <span className="col-start-2 col-end-4 text-[11px] text-subtle-foreground sm:hidden">
              <span className="font-mono tabular">{game.timeControl.label}</span> ·{" "}
              {game.timeControl.category} · {game.date}
            </span>
          </li>
        ))}
      </ul>

      <div className="mt-auto border-t px-4 py-2.5">
        <Link
          href="/analyze"
          className="inline-flex items-center gap-1.5 rounded text-xs font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        >
          Review a game in Analyze
          <ArrowRight aria-hidden className="size-3.5" />
        </Link>
      </div>
    </Panel>
  );
}
