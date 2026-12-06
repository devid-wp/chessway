"use client";

import { ArrowLeft, ArrowUpDown, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { EmptyState } from "@/components/page/empty-state";
import { Panel } from "@/components/page/panel";
import { ResultBadge } from "@/components/chess/result-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Chessboard } from "@/features/chess/components/chessboard";
import { MoveList } from "@/features/chess/components/move-list";
import { MoveNavigation } from "@/features/chess/components/move-navigation";
import { NotationExport } from "@/features/chess/components/notation-export";
import { PlayerPanel } from "@/features/chess/components/player-panel";
import { capturedPieces, fenAt, materialBalance, opposite } from "@/features/chess/lib/game-record";
import { parsePgn } from "@/features/chess/lib/notation";
import type { PlayerColor } from "@/features/chess/lib/types";
import { AnnotationFilter } from "@/components/chess/annotation-filter";
import { AnnotationMark } from "@/components/chess/move-annotation";
import {
  ANNOTATION_ORDER,
  NO_FILTER,
  annotationsByPly,
  filterPlies,
  isFiltering,
  type MoveFilter,
} from "@/features/chess/lib/move-annotations";
import { cn } from "@/lib/utils";
import type {
  AnnotationCounts,
  AnnotationKind,
  GameDetail,
  GameSummary,
  MoveEval,
} from "@/types/api";

import { useGameReview } from "../hooks/use-game-review";
import { formatEval, whiteWinChance } from "../lib/evaluation";
import { capitalize, formatGameDateTime } from "../lib/format";
import { AnalysisPanel } from "./analysis-panel";
import { VerticalEvalBar } from "./eval-bar";
import { EvalGraph } from "./eval-graph";
import { ChessComDisclaimer } from "./chesscom-disclaimer";

const TERMINATION: Record<string, string> = {
  win: "won",
  checkmated: "checkmated",
  resigned: "resigned",
  timeout: "lost on time",
  abandoned: "abandoned",
  agreed: "draw by agreement",
  repetition: "draw by repetition",
  stalemate: "stalemate",
  insufficient: "insufficient material",
  "50move": "draw by 50-move rule",
  timevsinsufficient: "timeout vs insufficient material",
};

/** "Win · Opponent resigned" from the stored per-player result codes. */
function describeResult(game: GameSummary): string {
  const mine = game.user_color === "white" ? game.white_result : game.black_result;
  const theirs = game.user_color === "white" ? game.black_result : game.white_result;
  const verb = (code: string) => TERMINATION[code] ?? code;
  if (game.result === "win") return `Won · opponent ${verb(theirs)}`;
  if (game.result === "loss") return `Lost · you ${verb(mine)}`;
  return `Draw · ${verb(mine)}`;
}

export function GameReview({ id, startPly = 0 }: { id: string; startPly?: number }) {
  const { load, analysis, analysisError, starting, analyse } = useGameReview(id);

  if (load.status === "loading") {
    return (
      <div
        role="status"
        aria-label="Loading game"
        className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_400px]"
      >
        <Skeleton className="aspect-square w-full max-w-[640px] rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  }
  if (load.status !== "ready") {
    return (
      <Panel>
        <EmptyState
          title={load.status === "not-found" ? "Game not found" : "Can't load this game"}
          description={
            load.status === "not-found"
              ? "It may have been removed when the Chess.com account was disconnected."
              : "Chessway's server didn't respond. Try again in a moment."
          }
          action={
            <Link href="/games" className={buttonVariants({ variant: "outline" })}>
              Back to My Games
            </Link>
          }
        />
      </Panel>
    );
  }
  return (
    <ReviewBody
      game={load.game}
      analysis={analysis}
      analysisError={analysisError}
      starting={starting}
      onAnalyse={analyse}
      startPly={startPly}
    />
  );
}

function ReviewBody({
  game,
  analysis,
  analysisError,
  starting,
  onAnalyse,
  startPly,
}: {
  game: GameDetail;
  analysis: ReturnType<typeof useGameReview>["analysis"];
  analysisError: string | null;
  starting: boolean;
  onAnalyse: (depth?: number) => void;
  startPly: number;
}) {
  // Parsed by the existing Chess Core (chess.js); no chess logic lives here.
  const parsed = useMemo(() => parsePgn(game.pgn), [game.pgn]);
  const [orientation, setOrientation] = useState<PlayerColor>(game.user_color);
  const [ply, setPly] = useState(Math.max(0, startPly));
  const [filter, setFilter] = useState<MoveFilter>(NO_FILTER);
  const moveEvals = analysis?.analysis?.status === "completed" ? analysis.analysis.moves : null;
  const annotations = useMemo(() => annotationsByPly(moveEvals), [moveEvals]);
  const scopedCounts = useMemo(
    () => countAnnotations(moveEvals ?? [], filter.side === "mine" ? game.user_color : null),
    [moveEvals, filter.side, game.user_color],
  );
  const shownPlies = useMemo(
    () =>
      moveEvals && isFiltering(filter) ? filterPlies(moveEvals, filter, game.user_color) : null,
    [moveEvals, filter, game.user_color],
  );

  if (!parsed.ok) {
    return (
      <Panel>
        <EmptyState
          title="This game's PGN can't be displayed"
          description={parsed.error}
          action={
            <Link href="/games" className={buttonVariants({ variant: "outline" })}>
              Back to My Games
            </Link>
          }
        />
      </Panel>
    );
  }

  const { record } = parsed.value;
  const total = record.moves.length;
  const current = Math.min(ply, total);
  const fen = fenAt(record, current);
  const lastMove = current > 0 ? (record.moves[current - 1] ?? null) : null;

  const completed = analysis?.analysis?.status === "completed" ? analysis.analysis : null;
  const aligned =
    completed?.positions != null &&
    completed.positions.length === total + 1 &&
    completed.positions.every((p, index) => p.ply === index);
  const position = completed?.positions && aligned ? (completed.positions[current] ?? null) : null;
  const move =
    completed?.moves && aligned && current > 0 ? (completed.moves[current - 1] ?? null) : null;

  const captured = capturedPieces(record.moves.slice(0, current));
  const balance = materialBalance(fen);
  const toMove = fen.split(" ")[1] === "b" ? "black" : "white";
  const finished = current === total;

  const colorOf = (color: PlayerColor) => {
    const mine = color === game.user_color;
    return {
      name: color === "white" ? game.white_username : game.black_username,
      rating: color === "white" ? game.white_rating : game.black_rating,
      you: mine,
    };
  };
  const panel = (color: PlayerColor) => {
    const info = colorOf(color);
    return (
      <PlayerPanel
        color={color}
        name={info.name}
        detail={`${info.rating ?? "Unrated"}${info.you ? " · You" : ""}`}
        toMove={!finished && toMove === color}
        captured={captured[color]}
        advantage={color === "white" ? Math.max(0, balance) : Math.max(0, -balance)}
        clockMs={null}
        clockRunning={false}
        result={finished && info.you ? game.result : null}
      />
    );
  };
  const top = opposite(orientation);

  const hasEval = Boolean(position);
  const reading = position ? formatEval(position) : "";
  const chance = position ? whiteWinChance(position) : 50;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          href="/games"
          className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft aria-hidden className="size-4" />
          My Games
        </Link>
        <a
          href={game.game_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
        >
          View on Chess.com
          <ExternalLink aria-hidden className="size-4" />
        </a>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div className="mx-auto flex w-full max-w-[min(100%,640px)] flex-col gap-3 lg:mx-0 lg:max-w-[min(100%,calc(100dvh-240px))]">
          {panel(top)}
          <div className="flex items-stretch gap-2">
            {hasEval && (
              <VerticalEvalBar
                whiteChance={chance}
                reading={reading}
                whiteAtBottom={orientation === "white"}
                label={`Evaluation ${reading}. White winning chance ${Math.round(chance)} percent`}
              />
            )}
            <div className="min-w-0 flex-1">
              <Chessboard
                fen={fen}
                orientation={orientation}
                lastMove={lastMove}
                label={`Game board, move ${current} of ${total}`}
              />
            </div>
          </div>
          {panel(orientation)}
          <div className="grid grid-cols-[1fr_auto] gap-2">
            <MoveNavigation ply={current} total={total} onChange={setPly} />
            <Button
              type="button"
              variant="outline"
              onClick={() => setOrientation(opposite)}
              aria-label="Flip board"
              title="Flip board"
            >
              <ArrowUpDown aria-hidden />
              Flip
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-5">
          <AnalysisPanel
            state={analysis}
            position={position}
            move={move}
            mismatch={Boolean(completed && !aligned)}
            starting={starting}
            onAnalyse={onAnalyse}
            onRefine={
              completed && completed.depth < (analysis?.engine.max_depth ?? completed.depth)
                ? () => onAnalyse(completed.depth + 1)
                : undefined
            }
          />
          {analysisError && (
            <p role="alert" className="text-sm text-loss">
              {analysisError}
            </p>
          )}
          {completed?.positions && aligned && (
            <Panel aria-labelledby="graph-title" className="flex flex-col gap-3 p-5">
              <div className="flex items-baseline justify-between">
                <h2 id="graph-title" className="text-lg font-semibold">
                  Evaluation graph
                </h2>
                <span className="text-[13px] text-muted-foreground tabular">{total} plies</span>
              </div>
              <EvalGraph positions={completed.positions} ply={current} onSelect={setPly} />
            </Panel>
          )}
          <Panel aria-labelledby="review-moves-title" className="flex flex-col">
            <div className="flex flex-col gap-3 px-5 pt-5 pb-3">
              <h2 id="review-moves-title" className="text-lg font-semibold">
                Move list
              </h2>
              {aligned && completed && (
                <AnnotationFilter filter={filter} onChange={setFilter} counts={scopedCounts} />
              )}
            </div>
            <MoveList
              moves={record.moves}
              initialFen={record.initialFen}
              ply={current}
              onSelect={setPly}
              annotations={aligned ? annotations : undefined}
              onlyPlies={aligned && shownPlies ? shownPlies : undefined}
              className="max-h-80 border-t px-1 py-1"
            />
            <div className="border-t p-4">
              <Link
                href={`/coach?game=${game.id}&ply=${current}`}
                className={cn(buttonVariants({ size: "lg" }), "w-full")}
              >
                {current > 0
                  ? `Ask AI Coach about move ${Math.ceil(current / 2)}`
                  : "Open in AI Coach"}
              </Link>
            </div>
          </Panel>
          {completed?.annotations && aligned && (
            <MistakeSummary game={game} counts={completed.annotations} />
          )}
          <GameInfo game={game} />
          <Panel aria-labelledby="review-pgn-title" className="p-5">
            <h2 id="review-pgn-title" className="mb-3 text-lg font-semibold">
              PGN
            </h2>
            <NotationExport
              fen={fen}
              pgn={game.pgn}
              fileName={`chessway-${game.opponent_username}-${game.ended_at.slice(0, 10)}.pgn`}
            />
          </Panel>
        </div>
      </div>
      <ChessComDisclaimer />
    </div>
  );
}

function countAnnotations(
  moves: readonly MoveEval[],
  side: "white" | "black" | null,
): AnnotationCounts {
  const counts = Object.fromEntries(ANNOTATION_ORDER.map((kind) => [kind, 0])) as AnnotationCounts;
  for (const move of moves) {
    if (move.annotation && (side === null || move.color === side)) {
      counts[move.annotation as AnnotationKind] += 1;
    }
  }
  return counts;
}

function GameInfo({ game }: { game: GameDetail }) {
  const rows: [string, string][] = [
    ["Result", describeResult(game)],
    [
      "Opponent",
      `${game.opponent_username}${game.opponent_rating ? ` (${game.opponent_rating})` : ""}`,
    ],
    ["You played", capitalize(game.user_color)],
    [
      "Time control",
      `${game.time_control_label} · ${capitalize(game.time_class)}${game.rated ? " · Rated" : " · Casual"}`,
    ],
    [
      "Opening",
      game.opening_name
        ? `${game.eco ? `${game.eco} · ` : ""}${game.opening_name}`
        : (game.eco ?? "–"),
    ],
    ["Played", formatGameDateTime(game.ended_at)],
    ["Moves", `${Math.ceil(game.ply_count / 2)} (${game.ply_count} plies)`],
  ];
  return (
    <Panel aria-labelledby="game-info-title" className="p-5">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 id="game-info-title" className="text-lg font-semibold">
          Game
        </h2>
        <ResultBadge result={game.result} />
      </div>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-subtle-foreground">{label}</dt>
            <dd className="text-right">{value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

function MistakeSummary({
  game,
  counts,
}: {
  game: GameDetail;
  counts: NonNullable<import("@/types/api").GameAnalysis["annotations"]>;
}) {
  const sides: [PlayerColor, string][] = [
    [game.user_color, "You"],
    [opposite(game.user_color), game.opponent_username],
  ];
  return (
    <Panel aria-labelledby="summary-title" className="p-5">
      <h2 id="summary-title" className="mb-3 text-lg font-semibold">
        Move quality
      </h2>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-subtle-foreground">
            <th scope="col" className="pb-1.5 text-left font-normal">
              <span className="sr-only">Player</span>
            </th>
            {ANNOTATION_ORDER.map((kind) => (
              <th key={kind} scope="col" className="pb-1.5 text-right font-normal">
                <AnnotationMark kind={kind} className="font-mono" />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sides.map(([color, name]) => (
            <tr key={color}>
              <th scope="row" className="max-w-[96px] truncate py-1 text-left font-medium">
                {name}
              </th>
              {ANNOTATION_ORDER.map((kind) => (
                <td
                  key={kind}
                  className={cn(
                    "py-1 text-right font-mono tabular",
                    counts[color][kind] === 0 && "text-subtle-foreground",
                  )}
                >
                  {counts[color][kind]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}
