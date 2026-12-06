"use client";

import { History, Link2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { EmptyState } from "@/components/page/empty-state";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusPill } from "@/components/ui/status-pill";
import { useCurrentUser } from "@/features/auth/auth-provider";
import { describeRating } from "@/features/dashboard/lib/ratings";
import { mainRating, tally, winRate } from "@/features/dashboard/lib/stats";
import { GameRow } from "@/features/games/components/game-row";
import { SyncButton } from "@/features/games/components/sync-button";
import { isImporting, useChessComConnection } from "@/features/games/hooks/use-chesscom-connection";
import { timeAgo } from "@/features/games/lib/format";
import { cn } from "@/lib/utils";
import { listGames } from "@/services/games";
import type { ChessComConnection, GamePage } from "@/types/api";

/** The most recent games used for the summary figures (the API's maximum page). */
const SAMPLE = 100;
const RECENT = 5;

type GamesState = { status: "loading" } | { status: "error" } | { status: "ready"; page: GamePage };

export function DashboardView() {
  const user = useCurrentUser();
  const { state, refresh, replace } = useChessComConnection();
  const connection = state.status === "ready" ? state.connection : null;
  const [games, setGames] = useState<GamesState>({ status: "loading" });

  // Reload as an import adds games.
  const username = connection?.username;
  const imported = connection?.games_imported;
  useEffect(() => {
    if (!username) return;
    const controller = new AbortController();
    listGames({ pageSize: SAMPLE }, controller.signal)
      .then((page) => setGames({ status: "ready", page }))
      .catch(() => {
        if (!controller.signal.aborted) setGames({ status: "error" });
      });
    return () => controller.abort();
  }, [username, imported]);

  return (
    <div className="flex flex-col gap-8">
      <header className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h1 className="text-[28px] leading-9 font-semibold tracking-[-0.02em] text-balance sm:text-4xl sm:leading-11">
            Welcome back, {user.display_name}
          </h1>
          <p className="text-base text-muted-foreground">
            {connection
              ? "Here is how your imported Chess.com games look."
              : "Connect your Chess.com account to see your games and progress here."}
          </p>
        </div>
        {connection && <SyncButton connection={connection} onChange={replace} />}
      </header>

      {state.status === "loading" ? (
        <DashboardSkeleton />
      ) : state.status === "error" ? (
        <Panel>
          <EmptyState
            icon={History}
            title="Can't load your dashboard"
            description="Chessway's server didn't respond. Check that the backend is running and try again."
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
            description="Connect your public Chess.com username to import your games, then open any of them for engine analysis."
            action={
              <Link href="/games" className={buttonVariants({ size: "lg" })}>
                Connect Chess.com
              </Link>
            }
          />
        </Panel>
      ) : (
        <Connected connection={connection} games={games} />
      )}
    </div>
  );
}

function Connected({ connection, games }: { connection: ChessComConnection; games: GamesState }) {
  const user = useCurrentUser();
  const importing = isImporting(connection);
  const page = games.status === "ready" ? games.page : null;
  const record = page ? tally(page.items) : null;
  const rate = record ? winRate(record) : null;
  const main = mainRating(user.ratings);
  const mainDisplay = main ? describeRating(main) : null;

  return (
    <>
      {importing && (
        <Panel role="status" className="flex flex-wrap items-center gap-3 px-5 py-4">
          <StatusPill tone="info" dot>
            Import in progress
          </StatusPill>
          <p className="text-sm text-muted-foreground">
            {connection.sync.archives_total
              ? `Month ${Math.min(connection.sync.archives_done + 1, connection.sync.archives_total)} of ${connection.sync.archives_total}`
              : "Looking up your game archives…"}
            {connection.sync.games_added > 0 &&
              ` · ${connection.sync.games_added} new games so far`}
          </p>
        </Panel>
      )}
      {(connection.sync.status === "failed" || connection.sync.status === "interrupted") && (
        <Panel role="alert" className="flex flex-wrap items-center gap-3 px-5 py-4">
          <StatusPill tone="loss" dot>
            Last import {connection.sync.status === "failed" ? "failed" : "interrupted"}
          </StatusPill>
          <Link href="/games" className="text-sm underline underline-offset-4">
            Details in My Games
          </Link>
        </Panel>
      )}

      <section
        aria-label="Summary"
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        <Stat label="Games imported" value={connection.games_imported.toLocaleString()} />
        <Stat
          label="Win rate"
          value={rate === null ? "–" : `${rate.toFixed(1)}%`}
          note={page && record ? `Last ${record.total} games` : undefined}
          loading={games.status === "loading" && !importing}
        />
        <Stat
          label="Record"
          value={record ? `${record.win}–${record.draw}–${record.loss}` : "–"}
          note={record ? "Wins–draws–losses" : undefined}
          loading={games.status === "loading" && !importing}
        />
        <Stat
          label="Current rating"
          value={mainDisplay?.value ?? "Unrated"}
          note={mainDisplay ? `${mainDisplay.label}, Glicko-2` : "No rated games yet"}
        />
      </section>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
        <Panel aria-labelledby="recent-title">
          <SectionHeader
            id="recent-title"
            title="Recent games"
            className="px-5 pt-5 pb-4"
            action={
              <Link href="/games" className="text-sm text-muted-foreground hover:text-foreground">
                View all
              </Link>
            }
          />
          <div className="border-t">
            {games.status === "loading" ? (
              <div className="flex flex-col gap-3 p-5">
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
              </div>
            ) : games.status === "error" ? (
              <EmptyState compact title="Can't load games" description="Try again in a moment." />
            ) : games.page.items.length === 0 ? (
              <EmptyState
                compact
                icon={History}
                title={importing ? "Importing your games" : "No games found"}
                description={
                  importing
                    ? "Games appear here as each month of your history is imported."
                    : "Chess.com has no public standard-chess games for this account yet."
                }
              />
            ) : (
              <ul className="divide-y">
                {games.page.items.slice(0, RECENT).map((game) => (
                  <li key={game.id}>
                    <GameRow game={game} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Panel>

        <div className="flex flex-col gap-5">
          <Panel aria-labelledby="ratings-title" className="p-5">
            <SectionHeader
              id="ratings-title"
              title="Ratings"
              description="Glicko-2, updated by rated online games."
              className="mb-4"
            />
            <dl className="grid grid-cols-2 gap-3">
              {user.ratings.map(describeRating).map((rating) => (
                <div
                  key={rating.pool}
                  aria-label={rating.description}
                  className="rounded-lg bg-surface-raised px-3 py-2.5"
                >
                  <dt className="text-[13px] text-muted-foreground">{rating.label}</dt>
                  <dd
                    className={cn(
                      "font-mono text-xl tabular",
                      rating.value === null && "text-sm text-subtle-foreground",
                    )}
                  >
                    {rating.value ?? "Unrated"}
                  </dd>
                </div>
              ))}
            </dl>
          </Panel>
          <Panel aria-labelledby="account-title" className="flex flex-col gap-3 p-5">
            <SectionHeader id="account-title" title="Chess.com" />
            <p className="text-sm text-muted-foreground">
              Connected as <span className="font-mono text-foreground">{connection.username}</span>
              {connection.last_synced_at && ` · synced ${timeAgo(connection.last_synced_at)}`}
            </p>
            <Link
              href="/games"
              className={cn(buttonVariants({ variant: "outline" }), "self-start")}
            >
              Manage in My Games
            </Link>
          </Panel>
        </div>
      </div>
    </>
  );
}

function Stat({
  label,
  value,
  note,
  loading,
}: {
  label: string;
  value: ReactNode;
  note?: string;
  loading?: boolean;
}) {
  return (
    <Panel className="flex flex-col gap-2 p-6">
      <p className="text-sm text-muted-foreground">{label}</p>
      {loading ? (
        <Skeleton className="h-10 w-24" />
      ) : (
        <p className="font-mono text-4xl leading-11 font-medium tracking-[-0.02em] tabular">
          {value}
        </p>
      )}
      {note && <p className="text-[13px] text-subtle-foreground">{note}</p>}
    </Panel>
  );
}

function DashboardSkeleton() {
  return (
    <div role="status" aria-label="Loading dashboard" className="flex flex-col gap-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-32 rounded-xl" />
        ))}
      </div>
      <Skeleton className="h-72 rounded-xl" />
    </div>
  );
}
