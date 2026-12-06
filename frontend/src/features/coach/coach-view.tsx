"use client";

import { History } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/page/empty-state";
import { PageHeader } from "@/components/page/page-header";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusPill } from "@/components/ui/status-pill";
import { Chessboard } from "@/features/chess/components/chessboard";
import { MoveNavigation } from "@/features/chess/components/move-navigation";
import { fenAt } from "@/features/chess/lib/game-record";
import { parsePgn } from "@/features/chess/lib/notation";
import { VerticalEvalBar } from "@/features/games/components/eval-bar";
import { GameRow } from "@/features/games/components/game-row";
import { useGameReview } from "@/features/games/hooks/use-game-review";
import { describeEval, formatEval, whiteWinChance } from "@/features/games/lib/evaluation";
import { AnnotatedSan } from "@/components/chess/move-annotation";
import { AnnotationFilter } from "@/components/chess/annotation-filter";
import {
  ANNOTATION_ORDER,
  NO_FILTER,
  filterPlies,
  isFiltering,
  type MoveFilter,
} from "@/features/chess/lib/move-annotations";
import { cn } from "@/lib/utils";
import { listGames } from "@/services/games";
import type { AnnotationCounts, GameDetail, GameSummary, MoveEval } from "@/types/api";

import { CoachChat } from "./components/coach-chat";
import type { BoardPreview } from "./components/variation-block";

export function CoachView() {
  const params = useSearchParams();
  const gameId = params.get("game");
  const startPly = Number.parseInt(params.get("ply") ?? "0", 10);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="AI Coach"
        description="Review a game position by position, grounded in Stockfish's findings."
      />
      {gameId ? (
        <CoachGame key={gameId} id={gameId} startPly={Number.isFinite(startPly) ? startPly : 0} />
      ) : (
        <GamePicker />
      )}
    </div>
  );
}

function GamePicker() {
  const [state, setState] = useState<
    { status: "loading" } | { status: "error" } | { status: "ready"; games: GameSummary[] }
  >({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    listGames({ pageSize: 10 }, controller.signal)
      .then((page) => setState({ status: "ready", games: page.items }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ status: "error" });
      });
    return () => controller.abort();
  }, []);

  return (
    <Panel aria-labelledby="picker-title">
      <SectionHeader
        id="picker-title"
        title="Choose a game to review"
        description="Open any game to see its board, engine evaluation and critical moments."
        className="px-5 pt-5 pb-4"
      />
      <div className="border-t">
        {state.status === "loading" ? (
          <div role="status" aria-label="Loading games" className="flex flex-col gap-3 p-5">
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        ) : state.status === "error" ? (
          <EmptyState compact title="Can't load games" description="Try again in a moment." />
        ) : state.games.length === 0 ? (
          <EmptyState
            compact
            icon={History}
            title="No games to review"
            description="Import your Chess.com games first, then come back to review one with the coach."
            action={
              <Link href="/games" className={buttonVariants({ variant: "outline" })}>
                Open My Games
              </Link>
            }
          />
        ) : (
          <ul className="divide-y">
            {state.games.map((game) => (
              <li key={game.id}>
                <GameRow game={game} href={`/coach?game=${game.id}`} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  );
}

function CoachGame({ id, startPly }: { id: string; startPly: number }) {
  const { load, analysis, starting, analyse } = useGameReview(id);

  if (load.status === "loading") {
    return (
      <div
        role="status"
        aria-label="Loading game"
        className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_420px]"
      >
        <Skeleton className="aspect-square w-full max-w-[680px] rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  }
  if (load.status !== "ready") {
    return (
      <Panel>
        <EmptyState
          title={load.status === "not-found" ? "Game not found" : "Can't load this game"}
          description="Pick another game to review."
          action={
            <Link href="/coach" className={buttonVariants({ variant: "outline" })}>
              Choose a game
            </Link>
          }
        />
      </Panel>
    );
  }
  return (
    <CoachBody
      game={load.game}
      analysis={analysis}
      startPly={startPly}
      starting={starting}
      onAnalyse={analyse}
    />
  );
}

function CoachBody({
  game,
  analysis,
  startPly,
  starting,
  onAnalyse,
}: {
  game: GameDetail;
  analysis: ReturnType<typeof useGameReview>["analysis"];
  startPly: number;
  starting: boolean;
  onAnalyse: (depth?: number) => void;
}) {
  const parsed = useMemo(() => parsePgn(game.pgn), [game.pgn]);
  const [ply, setPlyState] = useState(Math.max(0, startPly));
  const [preview, setPreview] = useState<BoardPreview | null>(null);
  const [filter, setFilter] = useState<MoveFilter>({ ...NO_FILTER, side: "mine" });

  // Showing a real position of the game always cancels a variation preview.
  const setPly = (next: number) => {
    setPreview(null);
    setPlyState(next);
  };

  if (!parsed.ok) {
    return (
      <Panel>
        <EmptyState title="This game's PGN can't be displayed" description={parsed.error} />
      </Panel>
    );
  }

  const { record } = parsed.value;
  const total = record.moves.length;
  const current = Math.min(ply, total);
  const gameFen = fenAt(record, current);
  const fen = preview?.fen ?? gameFen;
  const lastMove = preview
    ? preview.lastMove
    : current > 0
      ? (record.moves[current - 1] ?? null)
      : null;

  const state = analysis?.analysis ?? null;
  const completed = state?.status === "completed" ? state : null;
  const aligned =
    completed?.positions != null &&
    completed.positions.length === total + 1 &&
    completed.positions.every((p, index) => p.ply === index);
  const position = aligned ? (completed?.positions?.[current] ?? null) : null;
  const move: MoveEval | null =
    aligned && current > 0 ? (completed?.moves?.[current - 1] ?? null) : null;
  const moveEvals = aligned ? (completed?.moves ?? []) : [];
  const counts = countFor(moveEvals, filter.side === "mine" ? game.user_color : null);
  const keyPlies = filterPlies(
    moveEvals.filter((m) => m.annotation !== null),
    filter,
    game.user_color,
  );

  const reading = position ? formatEval(position) : "";
  const chance = position ? whiteWinChance(position) : 50;
  const moveNumber = `${Math.ceil(current / 2)}${current % 2 === 0 ? "..." : "."}`;

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_440px]">
      <div className="mx-auto flex w-full max-w-[min(100%,720px)] flex-col gap-3 lg:mx-0 lg:max-w-[min(100%,calc(100dvh-260px))]">
        <Panel className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3.5">
          <p className="min-w-0 truncate text-[15px]">
            <span className="font-medium">vs. {game.opponent_username}</span>
            {game.opponent_rating !== null && (
              <span className="font-mono text-muted-foreground"> ({game.opponent_rating})</span>
            )}
            <span className="text-muted-foreground">
              {" "}
              · {game.opening_name ?? "Unknown opening"}
            </span>
          </p>
          <span className="rounded-md bg-surface-raised px-2 py-1 font-mono text-[13px] ring-1 ring-border">
            {current === 0 ? (
              "Starting position"
            ) : (
              <>
                {moveNumber}{" "}
                <AnnotatedSan
                  san={move?.san ?? record.moves[current - 1]?.san ?? ""}
                  kind={move?.annotation}
                />
              </>
            )}
          </span>
        </Panel>
        <div className="flex items-stretch gap-2">
          {position && !preview && (
            <VerticalEvalBar
              whiteChance={chance}
              reading={reading}
              whiteAtBottom={game.user_color === "white"}
              label={`Evaluation ${reading}. White winning chance ${Math.round(chance)} percent`}
            />
          )}
          <div className="min-w-0 flex-1">
            <Chessboard
              fen={fen}
              orientation={game.user_color}
              lastMove={lastMove}
              label={
                preview
                  ? `Variation preview, ${preview.label}`
                  : `Game board, move ${current} of ${total}`
              }
            />
          </div>
        </div>
        {preview ? (
          <Panel className="flex items-center justify-between gap-3 px-4 py-2.5">
            <p className="text-sm">
              <span className="text-muted-foreground">Variation: </span>
              <span className="font-mono">{preview.label}</span>
            </p>
            <Button size="sm" variant="outline" onClick={() => setPreview(null)}>
              Back to the game
            </Button>
          </Panel>
        ) : (
          <MoveNavigation ply={current} total={total} onChange={setPly} />
        )}
        <Panel className="p-5">
          {position && !preview ? (
            <div className="flex flex-col gap-2">
              <p className="flex flex-wrap items-baseline gap-x-2">
                <span className="rounded-md bg-surface-raised px-2 py-0.5 font-mono text-lg tabular ring-1 ring-border">
                  {reading}
                </span>
                <span className="text-base">{describeEval(position)}</span>
              </p>
              {!position.terminal && position.best_move_san && (
                <p className="text-sm text-muted-foreground">
                  Engine best for {position.turn === "white" ? "White" : "Black"}:{" "}
                  <span className="font-mono text-foreground">{position.best_move_san}</span>
                  {position.pv.length > 1 && (
                    <>
                      {" · line "}
                      <span className="font-mono text-foreground">{position.pv.join(" ")}</span>
                    </>
                  )}
                </p>
              )}
              {move?.explanation && (
                <p className="text-sm leading-relaxed text-muted-foreground">{move.explanation}</p>
              )}
            </div>
          ) : preview ? (
            <p className="text-sm text-muted-foreground">
              This is a line suggested in the conversation, checked against the rules of chess. It
              is not an engine evaluation.
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">
              {state?.status === "completed"
                ? "The stored analysis doesn't match this game's moves, so no evaluation is shown."
                : "No engine evaluation for this game yet."}
            </p>
          )}
        </Panel>
      </div>

      <Panel aria-labelledby="coach-title" className="flex flex-col overflow-hidden">
        <div className="flex items-start justify-between gap-3 border-b px-5 py-4">
          <div>
            <h2 id="coach-title" className="text-lg font-semibold">
              Coach
            </h2>
            <p className="text-sm text-muted-foreground">
              Personal game review · {game.opening_name ?? "Unknown opening"}
            </p>
          </div>
          <Link
            href={`/games/${game.id}?ply=${current}`}
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            Full review
          </Link>
        </div>

        <div className="border-b px-5 py-4">
          {state === null || state.status === "failed" ? (
            <div className="flex flex-col items-start gap-3">
              <StatusPill tone={state?.status === "failed" ? "loss" : "neutral"} dot>
                {state?.status === "failed" ? "Analysis failed" : "Not analysed"}
              </StatusPill>
              <p className="text-sm text-muted-foreground">
                {state?.status === "failed"
                  ? (state.error ?? "The analysis failed.")
                  : "Without a Stockfish analysis the coach has no engine facts to explain, and will say so."}
              </p>
              {analysis?.engine.available !== false && (
                <Button onClick={() => onAnalyse()} disabled={starting}>
                  Analyse with Stockfish
                </Button>
              )}
            </div>
          ) : state.status !== "completed" ? (
            <div role="status" className="flex flex-col gap-2">
              <StatusPill tone="info" dot>
                {state.status === "pending" ? "Analysis pending" : "Analysis in progress"}
              </StatusPill>
              <p className="text-sm text-muted-foreground tabular">
                {state.positions_done} of {state.positions_total || "…"} positions
              </p>
            </div>
          ) : (
            <details className="group" open={isFiltering(filter) && filter.kinds.size > 0}>
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
                <span>Key moments</span>
                <span className="flex items-center gap-2 font-mono text-[13px]">
                  {ANNOTATION_ORDER.filter((kind) => counts[kind] > 0).map((kind) => (
                    <span key={kind}>
                      <AnnotatedSan san="" kind={kind} />
                      <span className="text-muted-foreground tabular">{counts[kind]}</span>
                    </span>
                  ))}
                </span>
              </summary>
              <div className="mt-3 flex flex-col gap-3">
                <AnnotationFilter filter={filter} onChange={setFilter} counts={counts} />
                <KeyMoments
                  moves={moveEvals}
                  plies={keyPlies}
                  current={preview ? -1 : current}
                  onSelect={setPly}
                />
                {completed?.complete_for_annotations === false &&
                  completed.depth < (analysis?.engine.max_depth ?? completed.depth) && (
                    <p className="text-[13px] leading-relaxed text-muted-foreground">
                      <span className="font-mono">!</span> and <span className="font-mono">!!</span>{" "}
                      can&rsquo;t be confirmed: this analysis has no runner-up line.{" "}
                      <button
                        type="button"
                        onClick={() => onAnalyse(completed.depth + 1)}
                        disabled={starting}
                        className="text-foreground underline underline-offset-2 disabled:opacity-50"
                      >
                        Refine annotations
                      </button>
                    </p>
                  )}
              </div>
            </details>
          )}
        </div>

        <CoachChat
          gameId={game.id}
          record={record}
          ply={current}
          move={move}
          hasEngine={aligned}
          previewFen={preview?.fen ?? null}
          onGoToPly={setPly}
          onPreview={setPreview}
        />
      </Panel>
    </div>
  );
}

function countFor(moves: readonly MoveEval[], side: "white" | "black" | null): AnnotationCounts {
  const counts = Object.fromEntries(ANNOTATION_ORDER.map((kind) => [kind, 0])) as AnnotationCounts;
  for (const move of moves) {
    if (move.annotation && (side === null || move.color === side)) counts[move.annotation] += 1;
  }
  return counts;
}

function KeyMoments({
  moves,
  plies,
  current,
  onSelect,
}: {
  moves: readonly MoveEval[];
  plies: readonly number[];
  current: number;
  onSelect: (ply: number) => void;
}) {
  const byPly = new Map(moves.map((m) => [m.ply, m]));
  if (plies.length === 0) {
    return <p className="text-sm text-muted-foreground">No moves match this filter.</p>;
  }
  return (
    <ul aria-label="Key moments" className="flex max-h-56 flex-col gap-1 overflow-y-auto">
      {plies.map((p) => {
        const m = byPly.get(p);
        if (!m?.san) return null;
        return (
          <li key={p}>
            <button
              type="button"
              onClick={() => onSelect(p)}
              aria-current={p === current ? "step" : undefined}
              className={cn(
                "flex w-full items-baseline justify-between gap-3 rounded-lg border border-transparent px-3 py-2 text-left transition-colors hover:bg-surface-raised focus-visible:outline-2 focus-visible:outline-ring",
                p === current && "border-border-strong bg-surface-raised",
              )}
            >
              <span className="text-sm">
                <span className="font-mono text-subtle-foreground">
                  {Math.ceil(p / 2)}
                  {m.color === "white" ? "." : "..."}
                </span>{" "}
                <AnnotatedSan san={m.san} kind={m.annotation} />
              </span>
              {m.best_move_san && m.best_move_uci !== m.uci && (
                <span className="text-[13px] text-muted-foreground">
                  best <span className="font-mono text-foreground">{m.best_move_san}</span>
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
