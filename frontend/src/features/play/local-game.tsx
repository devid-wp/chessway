"use client";

import { Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { StatusTag } from "@/components/page/status-tag";
import { Panel } from "@/components/page/panel";
import { Button } from "@/components/ui/button";
import { Chessboard } from "@/features/chess/components/chessboard";
import { MoveList } from "@/features/chess/components/move-list";
import { MoveNavigation } from "@/features/chess/components/move-navigation";
import { NotationExport } from "@/features/chess/components/notation-export";
import { PlayerPanel } from "@/features/chess/components/player-panel";
import { useChessGame } from "@/features/chess/hooks/use-chess-game";
import { clockNow, useGameClock } from "@/features/chess/hooks/use-game-clock";
import {
  clearSavedGame,
  useSavedGame,
  writeSavedGame,
} from "@/features/chess/hooks/use-saved-game";
import {
  flaggedSide,
  getTimeControl,
  timeLeft,
  type TimeControl,
} from "@/features/chess/lib/clock";
import {
  capturedPieces,
  checkedKingSquare,
  DEFAULT_POSITION,
  materialBalance,
  opposite,
  sideToMove,
  toPlayerColor,
} from "@/features/chess/lib/game-record";
import { exportPgn } from "@/features/chess/lib/notation";
import {
  agreedDrawOutcome,
  describeOutcome,
  resignationOutcome,
  timeoutOutcome,
} from "@/features/chess/lib/outcome";
import { serializeGame, type LocalGameSettings } from "@/features/chess/lib/saved-game";
import type { MoveInput, PlayerColor } from "@/features/chess/lib/types";
import { cn } from "@/lib/utils";

import { GameControls } from "./game-controls";
import { GameSetupForm, type ColorChoice } from "./game-setup-form";

const colorName = (color: PlayerColor) => (color === "white" ? "White" : "Black");

/** PGN TimeControl tag: seconds + increment, or "-" when untimed. */
function pgnTimeControl(control: TimeControl): string {
  if (control.initialMs === null) return "-";
  const base = control.initialMs / 1000;
  return control.incrementMs ? `${base}+${control.incrementMs / 1000}` : String(base);
}

/**
 * Local two-player game. chess.js (via useChessGame) owns the rules, the
 * clock hook owns time, and this component wires moves, flag fall, draw
 * offers, resignation and local persistence together.
 */
export function LocalGame() {
  const [phase, setPhase] = useState<"setup" | "playing">("setup");
  const [colorChoice, setColorChoice] = useState<ColorChoice>("white");
  const [timeControlId, setTimeControlId] = useState<TimeControl["id"]>("untimed");
  const [settings, setSettings] = useState<LocalGameSettings>({
    orientation: "white",
    timeControl: "untimed",
  });
  const [startedAt, setStartedAt] = useState<Date | null>(null);
  const [drawOffer, setDrawOffer] = useState<PlayerColor | null>(null);

  const game = useChessGame();
  const savedGame = useSavedGame();
  const control = getTimeControl(settings.timeControl);

  const { finish, liveFen } = game;
  const handleFlag = useCallback(
    (color: PlayerColor) => finish(timeoutOutcome(color, liveFen)),
    [finish, liveFen],
  );
  const clockApi = useGameClock(handleFlag);

  // Persist unfinished games; forget finished or abandoned ones.
  const { record, outcome } = game;
  const clockState = clockApi.clock;
  useEffect(() => {
    if (phase !== "playing") return;
    if (outcome || record.moves.length === 0) {
      clearSavedGame();
      return;
    }
    const save = () => {
      const t = clockNow();
      const clock = clockState
        ? {
            white: timeLeft(clockState, "white", t),
            black: timeLeft(clockState, "black", t),
            active: clockState.active,
          }
        : null;
      writeSavedGame(serializeGame(settings, record, clock));
    };
    save();
    window.addEventListener("pagehide", save);
    return () => window.removeEventListener("pagehide", save);
  }, [phase, outcome, record, clockState, settings]);

  function start(choice: ColorChoice, controlId: TimeControl["id"]) {
    const orientation = choice === "random" ? (Math.random() < 0.5 ? "white" : "black") : choice;
    clearSavedGame();
    setSettings({ orientation, timeControl: controlId });
    game.reset();
    clockApi.reset(getTimeControl(controlId));
    setDrawOffer(null);
    setStartedAt(new Date());
    setPhase("playing");
  }

  function resume() {
    if (!savedGame) return;
    setSettings(savedGame.settings);
    game.reset({ record: savedGame.record });
    clockApi.restore(savedGame.clock, clockNow());
    setDrawOffer(null);
    setStartedAt(new Date());
    setPhase("playing");
  }

  function handleMove(input: MoveInput): boolean {
    if (phase !== "playing") return false;
    const t = clockNow();
    if (clockApi.clock) {
      const flagged = flaggedSide(clockApi.clock, t);
      if (flagged) {
        clockApi.stop(t);
        handleFlag(flagged);
        return false;
      }
    }
    const result = game.move(input);
    if (!result) return false;
    setDrawOffer(null);
    if (result.outcome) clockApi.stop(t);
    else clockApi.afterMove(toPlayerColor(result.move.color), t);
    return true;
  }

  function resign() {
    const t = clockNow();
    game.finish(resignationOutcome(sideToMove(game.liveFen)));
    clockApi.stop(t);
  }

  function answerDraw(accept: boolean) {
    setDrawOffer(null);
    if (!accept) return;
    game.finish(agreedDrawOutcome());
    clockApi.stop(clockNow());
  }

  function abandon() {
    clearSavedGame();
    setPhase("setup");
    setTimeControlId(settings.timeControl);
  }

  const flip = () =>
    setSettings((current) => ({ ...current, orientation: opposite(current.orientation) }));

  const captured = useMemo(() => capturedPieces(game.record.moves), [game.record.moves]);
  const pgn = useMemo(
    () =>
      phase === "playing"
        ? exportPgn(game.record, {
            outcome: game.outcome,
            ...(startedAt ? { date: startedAt } : {}),
            headers: {
              Event: "Local game",
              White: "White (local)",
              Black: "Black (local)",
              TimeControl: pgnTimeControl(control),
            },
          })
        : "",
    [phase, game.record, game.outcome, startedAt, control],
  );

  // ---- Setup -------------------------------------------------------------
  if (phase === "setup") {
    const previewOrientation: PlayerColor = colorChoice === "black" ? "black" : "white";
    return (
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        {/* On small screens the form comes first so "Start game" is reachable without scrolling. */}
        <div className="order-last mx-auto w-full max-w-[min(100%,560px)] lg:order-none lg:mx-0 lg:max-w-[min(100%,calc(100dvh-200px))]">
          <Chessboard
            fen={DEFAULT_POSITION}
            orientation={previewOrientation}
            label="Board in the starting position"
          />
        </div>
        <GameSetupForm
          color={colorChoice}
          timeControl={timeControlId}
          onColorChange={setColorChoice}
          onTimeControlChange={setTimeControlId}
          onStart={() => start(colorChoice, timeControlId)}
          savedGame={savedGame}
          onResume={resume}
          onDiscard={clearSavedGame}
        />
      </div>
    );
  }

  // ---- Playing -----------------------------------------------------------
  const toMove = sideToMove(game.liveFen);
  const balance = materialBalance(game.liveFen);
  const inCheck = checkedKingSquare(game.liveFen) !== null;
  const status = game.outcome ? describeOutcome(game.outcome) : null;
  const resultFor = (color: PlayerColor) =>
    game.outcome
      ? game.outcome.winner === null
        ? "draw"
        : game.outcome.winner === color
          ? "win"
          : "loss"
      : null;

  const panel = (color: PlayerColor) => (
    <PlayerPanel
      color={color}
      name={colorName(color)}
      detail="Local player"
      toMove={!game.outcome && toMove === color}
      captured={captured[color]}
      advantage={color === "white" ? Math.max(0, balance) : Math.max(0, -balance)}
      clockMs={clockApi.display(color)}
      clockRunning={clockApi.clock?.active === color}
      result={resultFor(color)}
    />
  );

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="mx-auto flex w-full max-w-[min(100%,560px)] flex-col gap-2 lg:mx-0 lg:max-w-[min(100%,calc(100dvh-260px))]">
        {panel(opposite(settings.orientation))}
        <Chessboard
          fen={game.fen}
          orientation={settings.orientation}
          onMove={game.isLive && !game.outcome ? handleMove : undefined}
          lastMove={game.lastMove}
          label={`Chess board, ${colorName(toMove)} to move`}
        />
        {panel(settings.orientation)}
      </div>

      <div className="flex flex-col gap-4">
        <Panel aria-labelledby="game-title" className="flex flex-col gap-4 p-4">
          <div className="flex items-center justify-between gap-3">
            <h2 id="game-title" className="text-sm font-semibold">
              Local game
            </h2>
            <div className="flex gap-1.5">
              <StatusTag>Two-player</StatusTag>
              <StatusTag>{control.label}</StatusTag>
            </div>
          </div>

          <div
            role="status"
            aria-live="polite"
            className={cn(
              "rounded-md border px-3 py-2.5",
              status
                ? game.outcome?.winner
                  ? "border-win/30 bg-win/10"
                  : "border-draw/30 bg-draw/10"
                : "bg-background/40",
            )}
          >
            {status ? (
              <>
                <p className="text-sm font-semibold">{status.title}</p>
                <p className="text-xs text-muted-foreground">
                  {status.detail} · {game.outcome?.result}
                </p>
              </>
            ) : (
              <p className="flex items-center gap-2 text-sm font-medium">
                <span
                  aria-hidden
                  className={cn(
                    "size-3 rounded-[3px] ring-1 ring-inset",
                    toMove === "white"
                      ? "bg-[oklch(0.93_0.005_90)] ring-black/20"
                      : "bg-[oklch(0.13_0_0)] ring-white/20",
                  )}
                />
                {colorName(toMove)} to move
                {inCheck && <span className="text-loss">· Check</span>}
              </p>
            )}
          </div>

          <GameControls
            toMove={toMove}
            gameOver={Boolean(game.outcome)}
            drawOffer={drawOffer}
            onFlip={flip}
            onOfferDraw={() => setDrawOffer(toMove)}
            onAnswerDraw={answerDraw}
            onResign={resign}
            onNewGame={abandon}
            onRematch={() => start(settings.orientation, settings.timeControl)}
          />
        </Panel>

        <Panel aria-labelledby="moves-title" className="flex flex-col">
          <div className="flex items-center justify-between border-b px-4 py-3">
            <h2 id="moves-title" className="text-sm font-semibold">
              Moves
            </h2>
            {!game.isLive && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => game.view(game.livePly)}
              >
                <Undo2 aria-hidden />
                Back to game
              </Button>
            )}
          </div>
          <MoveList
            moves={game.record.moves}
            initialFen={game.record.initialFen}
            ply={game.ply}
            onSelect={game.view}
            emptyMessage="White to make the first move"
            className="max-h-64 py-1 lg:max-h-72"
          />
          <div className="border-t p-2">
            <MoveNavigation ply={game.ply} total={game.livePly} onChange={game.view} />
          </div>
        </Panel>

        <Panel aria-labelledby="export-title" className="p-4">
          <h2 id="export-title" className="mb-3 text-sm font-semibold">
            Export
          </h2>
          <NotationExport fen={game.fen} pgn={pgn} />
        </Panel>
      </div>
    </div>
  );
}
