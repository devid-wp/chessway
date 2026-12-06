"use client";

import { ChevronDown, Loader2, Play } from "lucide-react";

import { Panel } from "@/components/page/panel";
import { Button } from "@/components/ui/button";
import { StatusPill } from "@/components/ui/status-pill";
import { cn } from "@/lib/utils";
import type { AnalysisState, MoveEval, PositionEval } from "@/types/api";

import { AnnotatedSan } from "@/components/chess/move-annotation";
import { ANNOTATIONS, ERROR_KINDS } from "@/features/chess/lib/move-annotations";

import { CLASSIFICATION_LABEL, describeEval, formatEval } from "../lib/evaluation";

interface Props {
  state: AnalysisState | null;
  /** Position on the board, when the analysis covers this game. */
  position: PositionEval | null;
  /** Engine verdict on the move that led to `position`. */
  move: MoveEval | null;
  /** Engine data doesn't line up with the PGN shown (should not happen). */
  mismatch: boolean;
  starting: boolean;
  onAnalyse: (depth?: number) => void;
  /** Re-run one level deeper so the runner-up line is recorded (older analyses lack it). */
  onRefine?: () => void;
}

/** Analysis status, then the evaluation of the current position with expandable engine lines. */
export function AnalysisPanel({
  state,
  position,
  move,
  mismatch,
  starting,
  onAnalyse,
  onRefine,
}: Props) {
  const analysis = state?.analysis ?? null;
  const engine = state?.engine;
  const active = analysis?.status === "pending" || analysis?.status === "running";
  const completed = analysis?.status === "completed";

  return (
    <Panel aria-labelledby="engine-title" className="flex flex-col gap-4 p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 id="engine-title" className="text-lg font-semibold">
          Engine analysis
        </h2>
        {completed && (
          <span className="font-mono text-xs text-subtle-foreground">
            {analysis.engine ?? "Stockfish"} · depth {analysis.depth}
          </span>
        )}
        {active && (
          <StatusPill tone="info" dot>
            {analysis.status === "pending" ? "Analysis pending" : "Analysis in progress"}
          </StatusPill>
        )}
        {analysis?.status === "failed" && (
          <StatusPill tone="loss" dot>
            Analysis failed
          </StatusPill>
        )}
      </div>

      {active && analysis && (
        <div role="status" className="flex flex-col gap-2">
          <div
            role="progressbar"
            aria-label="Analysis progress"
            aria-valuemin={0}
            aria-valuemax={analysis.positions_total || 100}
            aria-valuenow={analysis.positions_done}
            className="h-1.5 overflow-hidden rounded-full bg-surface-raised"
          >
            <div
              className="h-full rounded-full bg-foreground transition-[width] duration-500"
              style={{
                width: `${Math.max(4, analysis.positions_total ? (analysis.positions_done / analysis.positions_total) * 100 : 0)}%`,
              }}
            />
          </div>
          <p className="flex items-center gap-2 text-[13px] text-muted-foreground tabular">
            <Loader2 aria-hidden className="size-3.5 animate-spin" />
            {analysis.positions_done} of {analysis.positions_total || "…"} positions · depth{" "}
            {analysis.depth}
          </p>
        </div>
      )}

      {!active && !completed && (
        <div className="flex flex-col items-start gap-3">
          {analysis?.status === "failed" ? (
            <p role="alert" className="text-sm text-loss">
              {analysis.error ?? "The analysis failed."}
            </p>
          ) : (
            <p className="text-sm leading-relaxed text-muted-foreground">
              This game hasn&rsquo;t been analysed yet. Stockfish runs on the Chessway server and
              evaluates every position; results are saved so it only runs once.
            </p>
          )}
          {engine && !engine.available ? (
            <p className="text-sm text-muted-foreground">
              Stockfish isn&rsquo;t installed on this server, so analysis is unavailable. Install it
              (<code className="font-mono">emerge games-board/stockfish</code> on Gentoo) or set{" "}
              <code className="font-mono">STOCKFISH_PATH</code>.
            </p>
          ) : (
            <Button size="lg" onClick={() => onAnalyse()} disabled={starting}>
              {starting ? <Loader2 aria-hidden className="animate-spin" /> : <Play aria-hidden />}
              {analysis?.status === "failed" ? "Try again" : "Analyse with Stockfish"}
            </Button>
          )}
        </div>
      )}

      {completed && mismatch && (
        <p role="alert" className="text-sm text-loss">
          The stored analysis doesn&rsquo;t match this game&rsquo;s moves, so it isn&rsquo;t shown.
        </p>
      )}

      {completed && analysis.complete_for_annotations === false && onRefine && (
        <div className="flex flex-col items-start gap-2 rounded-lg border bg-background/40 px-3 py-2.5">
          <p className="text-[13px] leading-relaxed text-muted-foreground">
            This analysis kept one engine line per position, so <span className="font-mono">!</span>{" "}
            and <span className="font-mono">!!</span> can&rsquo;t be confirmed. Refine it once to
            record the runner-up move.
          </p>
          <Button size="sm" variant="outline" onClick={onRefine} disabled={starting}>
            Refine annotations
          </Button>
        </div>
      )}

      {completed && !mismatch && position && (
        <div className="flex flex-col gap-3">
          <p className="flex flex-wrap items-baseline gap-x-2">
            <span className="font-mono text-2xl font-medium tracking-[-0.02em] tabular">
              {formatEval(position)}
            </span>
            <span className="text-base text-muted-foreground">· {describeEval(position)}</span>
          </p>

          {move && <MoveVerdict move={move} />}
          {position.terminal ? (
            <p className="text-sm text-muted-foreground">Game over in this position.</p>
          ) : (
            position.best_move_san && (
              <details className="group rounded-lg border bg-background/40">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-3 py-2.5 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
                  <span>
                    Best for {position.turn === "white" ? "White" : "Black"}:{" "}
                    <span className="font-mono">{position.best_move_san}</span>
                  </span>
                  <span className="flex items-center gap-1 text-[13px] font-normal text-muted-foreground">
                    Engine lines
                    <ChevronDown
                      aria-hidden
                      className="size-4 transition-transform group-open:rotate-180"
                    />
                  </span>
                </summary>
                <div className="border-t px-3 py-3">
                  <p className="mb-1 text-xs text-subtle-foreground">
                    Principal variation · depth {position.depth}
                  </p>
                  <p className="font-mono text-[13px] leading-relaxed break-words">
                    {position.pv.length > 0 ? position.pv.join(" ") : position.best_move_san}
                  </p>
                </div>
              </details>
            )
          )}
        </div>
      )}
    </Panel>
  );
}

/** The verdict on the move that led to the current position, with the server's explanation. */
function MoveVerdict({ move }: { move: MoveEval }) {
  const style = move.annotation ? ANNOTATIONS[move.annotation] : null;
  const isError = move.annotation !== null && ERROR_KINDS.includes(move.annotation);
  if (style && move.san) {
    return (
      <div className="flex flex-col gap-2">
        <p className="text-sm">
          <AnnotatedSan san={move.san} kind={move.annotation} className="font-medium" />
          <span className="text-muted-foreground"> · {style.label}</span>
        </p>
        {move.explanation && (
          <p
            className={cn(
              "rounded-lg px-3 py-2.5 text-sm leading-relaxed ring-1 ring-inset",
              style.chip,
            )}
          >
            {move.explanation}
            {move.evidence === "limited" && (
              <span className="mt-1 block text-[13px] text-muted-foreground">
                Limited evidence: Stockfish&rsquo;s runner-up line wasn&rsquo;t stored for this
                position.
              </span>
            )}
          </p>
        )}
        {isError && move.best_move_san && (
          <p className="text-sm text-muted-foreground">
            Better was{" "}
            <span className="font-mono font-medium text-foreground">{move.best_move_san}</span>{" "}
            (winning chance {move.win_chance_before.toFixed(0)}% →{" "}
            {move.win_chance_after.toFixed(0)}%).
          </p>
        )}
      </div>
    );
  }
  const note =
    move.reason === "forced"
      ? "Forced: the only legal move."
      : move.reason === "incomplete_analysis"
        ? "No verdict: the engine data for this move is incomplete."
        : move.reason === "sacrifice_when_winning"
          ? "A sacrifice while already winning isn't annotated."
          : null;
  return (
    <p className="text-sm text-muted-foreground">
      <span className="font-mono font-medium text-foreground">{move.san}</span> ·{" "}
      {CLASSIFICATION_LABEL[move.classification]}
      {note && <span className="block text-[13px]">{note}</span>}
    </p>
  );
}
