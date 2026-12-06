"use client";

import { ExternalLink, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { AnnotationMark } from "@/components/chess/move-annotation";
import { EmptyState } from "@/components/page/empty-state";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { buttonVariants } from "@/components/ui/button";
import { StatusPill } from "@/components/ui/status-pill";
import { Chessboard } from "@/features/chess/components/chessboard";
import {
  ANNOTATIONS,
  CATEGORY_HINT,
  CATEGORY_LABEL,
  PHASE_LABEL,
} from "@/features/chess/lib/move-annotations";
import { formatGameDateTime } from "@/features/games/lib/format";
import { cn } from "@/lib/utils";
import { getMoveInsights } from "@/services/coach";
import type { GameSummary, InsightExample, MoveInsights } from "@/types/api";

import { TILE_KINDS, errorRate, readiness, relativeShare } from "./lib/move-quality";

type Load = { status: "loading" } | { status: "error" } | { status: "ready"; data: MoveInsights };

/**
 * Move quality from Stockfish: counted over the player's analysed games only. Until enough
 * games are analysed nothing statistical is shown, just how many are, and how many are not.
 */
export function MoveQuality({ games }: { games: readonly GameSummary[] }) {
  const [load, setLoad] = useState<Load>({ status: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    getMoveInsights(controller.signal)
      .then((data) => setLoad({ status: "ready", data }))
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ status: "error" });
      });
    return () => controller.abort();
  }, []);
  const byId = useMemo(() => new Map(games.map((g) => [g.id, g])), [games]);

  if (load.status === "loading") {
    return (
      <Panel className="p-6">
        <p role="status" className="text-sm text-muted-foreground">
          Loading move quality…
        </p>
      </Panel>
    );
  }
  if (load.status === "error") {
    return (
      <Panel className="p-6">
        <p className="text-sm text-muted-foreground">
          Move quality couldn&rsquo;t be loaded. Try again in a moment.
        </p>
      </Panel>
    );
  }
  const data = load.data;
  return (
    <section aria-labelledby="quality-title" className="flex flex-col gap-5">
      <Panel className="flex flex-col gap-5 p-6">
        <SectionHeader
          id="quality-title"
          title="Move quality"
          description="Counted from Stockfish analyses of your own moves, across all analysed games (not limited by the time range)."
        />
        <Coverage data={data} />
        {data.ready && data.counts ? (
          <>
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {TILE_KINDS.map((kind) => {
                const style = ANNOTATIONS[kind];
                return (
                  <div
                    key={kind}
                    className={cn(
                      "rounded-lg px-3.5 py-3 ring-1 ring-inset",
                      data.counts?.[kind] ? style.chip : "bg-transparent ring-border",
                    )}
                  >
                    <dt className="flex items-baseline gap-1.5 text-sm text-muted-foreground">
                      <AnnotationMark kind={kind} className="font-mono" />
                      {style.label}
                    </dt>
                    <dd className="font-mono text-2xl tabular">{data.counts?.[kind]}</dd>
                  </div>
                );
              })}
            </dl>
            <p className="text-sm text-muted-foreground tabular">
              {data.moves_analyzed?.toLocaleString()} of your moves analysed
              {errorRate(data) !== null && <> · {errorRate(data)} errors per 100 moves</>}
            </p>
            {(data.limited_evidence_games ?? 0) > 0 && (
              <p className="text-[13px] leading-relaxed text-muted-foreground">
                {data.limited_evidence_games} analysed{" "}
                {data.limited_evidence_games === 1 ? "game was" : "games were"} stored without
                Stockfish&rsquo;s runner-up line, so <span className="font-mono">!</span> and{" "}
                <span className="font-mono">!!</span> can&rsquo;t be counted there. Open a game and
                use &ldquo;Refine annotations&rdquo; to include it.
              </p>
            )}
          </>
        ) : null}
      </Panel>

      {data.ready && data.categories.length > 0 && (
        <div className="grid gap-5 md:grid-cols-2">
          <Panel className="p-6">
            <SectionHeader
              title="Most frequent error types"
              description="Dubious moves, mistakes and blunders, grouped by what went wrong."
              className="mb-3"
            />
            <ul className="flex flex-col gap-4">
              {data.categories.map((category) => (
                <li key={category.category}>
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-base">{CATEGORY_LABEL[category.category]}</span>
                    <span className="font-mono text-sm text-muted-foreground tabular">
                      {category.errors} in {category.games}{" "}
                      {category.games === 1 ? "game" : "games"}
                    </span>
                  </div>
                  <div
                    role="img"
                    aria-label={`${category.errors} errors`}
                    className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface-raised"
                  >
                    <div
                      className="h-full rounded-full bg-foreground/80"
                      style={{
                        width: `${relativeShare(category.errors, data.categories[0]?.errors ?? 0)}%`,
                      }}
                    />
                  </div>
                  <p className="mt-1.5 text-[13px] text-muted-foreground">
                    {CATEGORY_HINT[category.category]}
                  </p>
                </li>
              ))}
            </ul>
          </Panel>

          <div className="flex flex-col gap-5">
            <Panel className="p-6">
              <SectionHeader
                title="By game phase"
                description="Errors per phase of the game."
                className="mb-2"
              />
              <ul className="divide-y">
                {data.phases.map((phase) => (
                  <li key={phase.phase} className="flex items-center justify-between gap-4 py-3">
                    <span className="text-base">{PHASE_LABEL[phase.phase]}</span>
                    <span className="flex items-baseline gap-3 text-sm text-muted-foreground">
                      {phase.moves} moves
                      <span className="w-14 text-right font-mono text-base text-foreground tabular">
                        {phase.errors} err.
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel className="p-6">
              <SectionHeader
                title="Recurring weaknesses"
                description="Error types that show up in more than one game."
                className="mb-2"
              />
              {data.recurring.length === 0 ? (
                <p className="py-3 text-sm text-muted-foreground">
                  No error type repeats across games yet.
                </p>
              ) : (
                <ul className="flex flex-col gap-3">
                  {data.recurring.map((item) => (
                    <li key={item.category} className="flex flex-col gap-1.5">
                      <p className="text-base">
                        {CATEGORY_LABEL[item.category]}{" "}
                        <span className="text-sm text-muted-foreground">
                          · {item.errors} errors in {item.games} games
                        </span>
                      </p>
                      <ul className="flex flex-wrap gap-1.5">
                        {item.game_ids.slice(0, 6).map((id) => {
                          const game = byId.get(id);
                          return (
                            <li key={id}>
                              <Link
                                href={`/games/${id}`}
                                className="inline-flex rounded-md border bg-background px-2 py-1 text-[13px] text-muted-foreground hover:border-border-strong hover:text-foreground"
                              >
                                {game ? `vs. ${game.opponent_username}` : "Game"}
                              </Link>
                            </li>
                          );
                        })}
                      </ul>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
          </div>
        </div>
      )}

      {data.ready && data.examples.length > 0 && (
        <Panel aria-labelledby="examples-title" className="p-6">
          <SectionHeader
            id="examples-title"
            title="Example positions"
            description="The costliest move of each error type, and your brilliant moves."
            className="mb-4"
          />
          <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
            {data.examples.map((example) => (
              <li key={`${example.game_id}-${example.ply}`}>
                <Example example={example} />
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </section>
  );
}

function Coverage({ data }: { data: MoveInsights }) {
  if (data.total_games === 0) return null;
  const percent = readiness(data);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill tone={data.analyzed_games > 0 ? "win" : "neutral"} dot>
          {data.analyzed_games} analysed
        </StatusPill>
        <StatusPill tone="neutral">{data.unanalyzed_games} not analysed</StatusPill>
      </div>
      {!data.ready && (
        <EmptyState
          compact
          icon={Sparkles}
          title={`Analyse ${data.min_games - data.analyzed_games} more ${data.min_games - data.analyzed_games === 1 ? "game" : "games"} to see your move quality`}
          description={`Statistics need at least ${data.min_games} games analysed by Stockfish, so they reflect real patterns instead of one lucky or unlucky game. Open a game in My Games and choose “Analyse with Stockfish”.`}
          action={
            <div className="flex flex-col items-center gap-3">
              <div
                role="progressbar"
                aria-label="Games analysed"
                aria-valuemin={0}
                aria-valuemax={data.min_games}
                aria-valuenow={data.analyzed_games}
                className="h-1.5 w-48 overflow-hidden rounded-full bg-surface-raised"
              >
                <div
                  className="h-full rounded-full bg-foreground"
                  style={{ width: `${percent}%` }}
                />
              </div>
              <Link href="/games" className={buttonVariants({ variant: "outline" })}>
                Open My Games
              </Link>
            </div>
          }
        />
      )}
    </div>
  );
}

function Example({ example }: { example: InsightExample }) {
  const style = ANNOTATIONS[example.annotation];
  return (
    <article className="flex flex-col gap-3">
      <div className="mx-auto w-full max-w-[280px]">
        <Chessboard
          fen={example.fen_before}
          orientation={example.user_color}
          label={`Position before ${example.san ?? "the move"} against ${example.opponent_username}`}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <p className="text-sm">
          <span className="font-mono text-base font-medium">
            {example.san}
            <AnnotationMark kind={example.annotation} />
          </span>
          <span className="text-muted-foreground"> · {style.label}</span>
          {example.category && (
            <span className="text-muted-foreground"> · {CATEGORY_LABEL[example.category]}</span>
          )}
        </p>
        {example.explanation && (
          <p className="text-[13px] leading-relaxed text-muted-foreground">{example.explanation}</p>
        )}
        <p className="text-xs text-subtle-foreground">
          vs. {example.opponent_username} · {formatGameDateTime(example.ended_at)}
        </p>
        <div className="flex gap-2 pt-0.5">
          <Link
            href={`/games/${example.game_id}?ply=${example.ply}`}
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            Review <ExternalLink aria-hidden />
          </Link>
          <Link
            href={`/coach?game=${example.game_id}&ply=${example.ply - 1}`}
            className={buttonVariants({ variant: "ghost", size: "sm" })}
          >
            Ask the coach
          </Link>
        </div>
      </div>
    </article>
  );
}
