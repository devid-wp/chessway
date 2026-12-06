"use client";

import { BarChart3, Link2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/page/empty-state";
import { PageHeader } from "@/components/page/page-header";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { Button, buttonVariants } from "@/components/ui/button";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Skeleton } from "@/components/ui/skeleton";
import { tally } from "@/features/dashboard/lib/stats";
import { useChessComConnection } from "@/features/games/hooks/use-chesscom-connection";
import { capitalize } from "@/features/games/lib/format";
import { cn } from "@/lib/utils";
import { listGames } from "@/services/games";
import type { GameSummary } from "@/types/api";

import { MoveQuality } from "./move-quality";
import {
  RANGE_OPTIONS,
  filterByRange,
  groupBy,
  openingGroups,
  splitOpeningKey,
  type Group,
  type Range,
} from "./lib/insights";

/** Pages of 100 games fetched at most (500 games), newest first. */
const MAX_PAGES = 5;

type Load =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; games: GameSummary[]; total: number };

async function loadGames(signal: AbortSignal) {
  const games: GameSummary[] = [];
  let total = 0;
  for (let page = 1; page <= MAX_PAGES; page++) {
    const result = await listGames({ page, pageSize: 100 }, signal);
    games.push(...result.items);
    total = result.total;
    if (games.length >= total) break;
  }
  return { games, total };
}

export function InsightsView() {
  const { state, refresh } = useChessComConnection();
  const connection = state.status === "ready" ? state.connection : null;
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [range, setRange] = useState<Range>("90d");

  const username = connection?.username;
  const imported = connection?.games_imported;
  useEffect(() => {
    if (!username) return;
    const controller = new AbortController();
    loadGames(controller.signal)
      .then((data) => setLoad({ status: "ready", ...data }))
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ status: "error" });
      });
    return () => controller.abort();
  }, [username, imported]);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Insights"
        description="Patterns computed from your imported games. Nothing here is estimated: every figure is counted from real results."
        actions={
          <SegmentedControl
            label="Time range"
            options={RANGE_OPTIONS}
            value={range}
            onChange={setRange}
          />
        }
      />
      {state.status === "loading" || (connection && load.status === "loading") ? (
        <div role="status" aria-label="Loading insights" className="flex flex-col gap-5">
          <Skeleton className="h-40 rounded-xl" />
          <Skeleton className="h-72 rounded-xl" />
        </div>
      ) : state.status === "error" || load.status === "error" ? (
        <Panel>
          <EmptyState
            icon={BarChart3}
            title="Can't load insights"
            description="Chessway's server didn't respond. Try again in a moment."
            action={
              <Button variant="outline" onClick={() => void refresh()}>
                Try again
              </Button>
            }
          />
        </Panel>
      ) : connection === null ? (
        <Panel>
          <EmptyState
            icon={Link2}
            title="No games imported yet"
            description="Insights appear once you connect Chess.com and import your games."
            action={
              <Link href="/games" className={buttonVariants({ size: "lg" })}>
                Connect Chess.com
              </Link>
            }
          />
        </Panel>
      ) : load.status === "ready" ? (
        <Insights
          games={filterByRange(load.games, range)}
          sampled={load.games.length < load.total}
          total={load.total}
          range={range}
        />
      ) : null}
    </div>
  );
}

function Insights({
  games,
  sampled,
  total,
  range,
}: {
  games: GameSummary[];
  sampled: boolean;
  total: number;
  range: Range;
}) {
  const record = useMemo(() => tally(games), [games]);
  const openings = useMemo(() => openingGroups(games), [games]);
  const byColor = useMemo(() => groupBy(games, (g) => g.user_color), [games]);
  const byTime = useMemo(() => groupBy(games, (g) => g.time_class), [games]);

  if (games.length === 0) {
    return (
      <Panel>
        <EmptyState
          icon={BarChart3}
          title="No games in this period"
          description={
            range === "all"
              ? "Import games from My Games to see insights."
              : "Try a longer time range."
          }
        />
      </Panel>
    );
  }

  return (
    <>
      <p className="-mt-3 text-base text-muted-foreground">
        Based on {games.length.toLocaleString()} {games.length === 1 ? "game" : "games"}
        {sampled && ` (the latest ${(500).toLocaleString()} of ${total.toLocaleString()} imported)`}
        .
      </p>

      <Panel aria-labelledby="results-title" className="flex flex-col gap-4 p-6">
        <SectionHeader id="results-title" title="Results" />
        <ResultBar record={record} />
        <dl className="grid grid-cols-3 gap-4">
          {(
            [
              ["Wins", record.win, "text-win"],
              ["Draws", record.draw, "text-muted-foreground"],
              ["Losses", record.loss, "text-loss"],
            ] as const
          ).map(([label, count, tone]) => (
            <div key={label}>
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className={cn("font-mono text-3xl tabular", tone)}>{count}</dd>
            </div>
          ))}
        </dl>
      </Panel>

      <Panel aria-labelledby="openings-title" className="p-6">
        <SectionHeader
          id="openings-title"
          title="Which openings perform best?"
          description="Top 5 by games played, with your actual win rate."
          className="mb-2"
        />
        {openings.length === 0 ? (
          <p className="py-6 text-sm text-muted-foreground">No opening names recorded.</p>
        ) : (
          <ul className="divide-y">
            {openings.slice(0, 5).map((opening) => (
              <OpeningRow key={opening.key} group={opening} />
            ))}
          </ul>
        )}
      </Panel>

      <div className="grid gap-5 md:grid-cols-2">
        <Breakdown title="By colour" groups={byColor} />
        <Breakdown title="By time control" groups={byTime} />
      </div>

      <MoveQuality games={games} />
    </>
  );
}

function ResultBar({
  record,
}: {
  record: { win: number; draw: number; loss: number; total: number };
}) {
  const pct = (n: number) => `${(n / record.total) * 100}%`;
  return (
    <div
      role="img"
      aria-label={`${record.win} wins, ${record.draw} draws, ${record.loss} losses`}
      className="flex h-2.5 overflow-hidden rounded-full bg-surface-raised"
    >
      <div className="bg-win" style={{ width: pct(record.win) }} />
      <div className="bg-subtle-foreground" style={{ width: pct(record.draw) }} />
      <div className="bg-loss" style={{ width: pct(record.loss) }} />
    </div>
  );
}

function OpeningRow({ group }: { group: Group }) {
  const { name, color } = splitOpeningKey(group.key);
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-2 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(120px,240px)_56px]">
      <div className="min-w-0">
        <p className="truncate text-base font-medium">{name}</p>
        <p className="text-sm text-muted-foreground">
          {capitalize(color)} · {group.total} {group.total === 1 ? "game" : "games"}
        </p>
      </div>
      <div
        role="img"
        aria-label={`Win rate ${Math.round(group.rate)} percent`}
        className="hidden h-1.5 overflow-hidden rounded-full bg-surface-raised sm:block"
      >
        <div
          className={cn("h-full rounded-full", group.rate >= 50 ? "bg-foreground" : "bg-loss")}
          style={{ width: `${group.rate}%` }}
        />
      </div>
      <span className="text-right font-mono text-base tabular">{Math.round(group.rate)}%</span>
    </li>
  );
}

function Breakdown({ title, groups }: { title: string; groups: Group[] }) {
  return (
    <Panel className="p-6">
      <SectionHeader title={title} description="Win rate and games played" className="mb-2" />
      <ul className="divide-y">
        {groups.map((group) => (
          <li key={group.key} className="flex items-center justify-between gap-4 py-3">
            <span className="text-base">{capitalize(group.key)}</span>
            <span className="flex items-baseline gap-3 text-sm text-muted-foreground">
              {group.total} {group.total === 1 ? "game" : "games"}
              <span className="w-12 text-right font-mono text-base text-foreground tabular">
                {Math.round(group.rate)}%
              </span>
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
