"use client";

import { ArrowUpDown, Cpu, RotateCcw, Upload } from "lucide-react";
import { useCallback, useMemo, useState } from "react";

import { Panel } from "@/components/page/panel";
import { Button } from "@/components/ui/button";
import { Chessboard } from "@/features/chess/components/chessboard";
import { MoveList } from "@/features/chess/components/move-list";
import { MoveNavigation } from "@/features/chess/components/move-navigation";
import { NotationExport } from "@/features/chess/components/notation-export";
import {
  chessAt,
  checkedKingSquare,
  createRecord,
  fenAt,
  opposite,
  playMove,
  sideToMove,
} from "@/features/chess/lib/game-record";
import { exportPgn, looksLikeFen, parseGameInput } from "@/features/chess/lib/notation";
import { boardOutcome, describeOutcome } from "@/features/chess/lib/outcome";
import type { GameRecord, MoveInput, PlayerColor } from "@/features/chess/lib/types";
import { cn } from "@/lib/utils";

interface AnalysisState {
  record: GameRecord;
  ply: number;
  headers: Record<string, string>;
}

const fresh = (): AnalysisState => ({ record: createRecord(), ply: 0, headers: {} });

/**
 * Position explorer: load FEN or PGN, step through the moves and try other
 * moves from any position. Playing a move before the end of the line
 * replaces the rest of the line. No engine is connected.
 */
export function AnalysisBoard() {
  const [state, setState] = useState<AnalysisState>(fresh);
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [orientation, setOrientation] = useState<PlayerColor>("white");

  const { record, ply, headers } = state;
  const fen = fenAt(record, ply);
  const lastMove = ply > 0 ? (record.moves[ply - 1] ?? null) : null;
  const total = record.moves.length;

  const position = useMemo(() => {
    const chess = chessAt(record, ply);
    return {
      outcome: boardOutcome(chess),
      check: checkedKingSquare(fen) !== null,
      toMove: sideToMove(fen),
    };
  }, [record, ply, fen]);

  const pgn = useMemo(() => {
    const final = boardOutcome(chessAt(record));
    return exportPgn(record, { headers, outcome: final });
  }, [record, headers]);

  const goTo = useCallback((target: number) => {
    setState((current) => ({
      ...current,
      ply: Math.min(current.record.moves.length, Math.max(0, target)),
    }));
  }, []);

  function handleMove(move: MoveInput): boolean {
    const result = playMove(record, move, ply);
    if (!result) return false;
    const replaced = total - ply;
    // The game no longer matches the loaded result, so drop it.
    const { Result: _result, ...rest } = headers;
    void _result;
    setState({ record: result.record, ply: ply + 1, headers: rest });
    setNotice(
      replaced > 0
        ? `New line: replaced ${replaced} later move${replaced === 1 ? "" : "s"}.`
        : null,
    );
    return true;
  }

  function load() {
    const parsed = parseGameInput(input);
    if (!parsed.ok) {
      setError(parsed.error);
      return;
    }
    const { record: loaded, headers: loadedHeaders } = parsed.value;
    setError(null);
    setState({ record: loaded, ply: 0, headers: loadedHeaders });
    setOrientation(loaded.moves.length === 0 ? sideToMove(loaded.initialFen) : "white");
    setNotice(
      loaded.moves.length
        ? `Loaded ${loaded.moves.length} half-moves. Use → to step through.`
        : "Position loaded.",
    );
  }

  function resetBoard() {
    setState(fresh());
    setError(null);
    setNotice("Board reset to the standard starting position.");
  }

  const players =
    headers.White || headers.Black ? `${headers.White ?? "?"} – ${headers.Black ?? "?"}` : null;
  const status = position.outcome ? describeOutcome(position.outcome) : null;

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="mx-auto flex w-full max-w-[min(100%,560px)] flex-col gap-3 lg:mx-0 lg:max-w-[min(100%,calc(100dvh-240px))]">
        <Chessboard
          fen={fen}
          orientation={orientation}
          onMove={handleMove}
          lastMove={lastMove}
          label={`Analysis board, ${position.toMove} to move`}
        />
        <div className="grid grid-cols-[1fr_auto] gap-2">
          <MoveNavigation ply={ply} total={total} onChange={goTo} />
          <Button
            type="button"
            variant="outline"
            className="h-9"
            onClick={() => setOrientation(opposite)}
            aria-label="Flip board"
            title="Flip board"
          >
            <ArrowUpDown aria-hidden />
          </Button>
        </div>
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs"
        >
          <span className="text-muted-foreground">
            {status ? (
              <span className="font-medium text-foreground">
                {status.title} · {status.detail}
              </span>
            ) : (
              <>
                <span className="text-foreground capitalize">{position.toMove}</span> to move
                {position.check && <span className="text-loss"> · Check</span>}
              </>
            )}
            <span className="text-subtle-foreground">
              {" "}
              · ply {ply}/{total}
            </span>
          </span>
          <span className="flex items-center gap-1.5 text-subtle-foreground">
            <Cpu aria-hidden className="size-3.5" />
            Engine analysis not connected
          </span>
        </div>
      </div>

      <div className="flex flex-col gap-4">
        <Panel aria-labelledby="load-title" className="flex flex-col">
          <div className="border-b px-4 py-3">
            <h2 id="load-title" className="text-sm font-semibold">
              Load a game
            </h2>
            <p className="text-xs text-muted-foreground">Paste a PGN or a FEN position.</p>
          </div>
          <form
            className="flex flex-col gap-3 p-4"
            onSubmit={(event) => {
              event.preventDefault();
              load();
            }}
          >
            <label htmlFor="game-input" className="sr-only">
              PGN or FEN
            </label>
            <textarea
              id="game-input"
              rows={5}
              spellCheck={false}
              value={input}
              onChange={(event) => {
                setInput(event.target.value);
                if (error) setError(null);
              }}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? "game-input-error" : undefined}
              placeholder={'[Event "Casual game"]\n1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 …'}
              className={cn(
                "w-full resize-y rounded-md border bg-background/50 px-3 py-2.5 font-mono text-xs leading-relaxed text-foreground placeholder:text-subtle-foreground focus-visible:border-primary/60 focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring/40",
                error && "border-loss/60",
              )}
            />
            {error && (
              <p id="game-input-error" role="alert" className="text-xs text-loss">
                {error}
              </p>
            )}
            <div className="grid grid-cols-2 gap-2">
              <Button type="submit" disabled={!input.trim()}>
                <Upload aria-hidden />
                Load {input.trim() ? (looksLikeFen(input) ? "FEN" : "PGN") : ""}
              </Button>
              <Button type="button" variant="outline" onClick={resetBoard}>
                <RotateCcw aria-hidden />
                Reset board
              </Button>
            </div>
          </form>
        </Panel>

        <Panel aria-labelledby="analysis-moves-title" className="flex flex-col">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <h2 id="analysis-moves-title" className="text-sm font-semibold">
              Moves
            </h2>
            {players && <span className="truncate text-xs text-muted-foreground">{players}</span>}
          </div>
          {notice && (
            <p role="status" className="border-b px-4 py-2 text-xs text-muted-foreground">
              {notice}
            </p>
          )}
          <MoveList
            moves={record.moves}
            initialFen={record.initialFen}
            ply={ply}
            onSelect={goTo}
            emptyMessage="Make a move on the board or load a game"
            className="max-h-72 py-1"
          />
        </Panel>

        <Panel aria-labelledby="analysis-export-title" className="p-4">
          <h2 id="analysis-export-title" className="mb-3 text-sm font-semibold">
            Export
          </h2>
          <NotationExport fen={fen} pgn={pgn} fileName="chessway-analysis.pgn" />
        </Panel>
      </div>
    </div>
  );
}
