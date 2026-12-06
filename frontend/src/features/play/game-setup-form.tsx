"use client";

import { History, Play } from "lucide-react";

import { StatusTag } from "@/components/page/status-tag";
import { Panel } from "@/components/page/panel";
import { Button } from "@/components/ui/button";
import { TIME_CONTROLS, type TimeControl } from "@/features/chess/lib/clock";
import type { RestoredGame } from "@/features/chess/lib/saved-game";
import { cn } from "@/lib/utils";

export type ColorChoice = "white" | "random" | "black";

const COLORS: readonly { id: ColorChoice; label: string }[] = [
  { id: "white", label: "White" },
  { id: "random", label: "Random" },
  { id: "black", label: "Black" },
];

const optionClass =
  "cursor-pointer rounded-md border bg-background/40 transition-colors hover:border-foreground/20 has-[:checked]:border-primary/60 has-[:checked]:bg-primary/10 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-1 has-[:focus-visible]:outline-ring";

function Swatch({ color }: { color: ColorChoice }) {
  return (
    <span
      aria-hidden
      className={cn(
        "size-4 rounded-[3px] ring-1 ring-inset",
        color === "white" && "bg-[oklch(0.93_0.005_90)] ring-black/20",
        color === "black" && "bg-[oklch(0.13_0_0)] ring-white/20",
        color === "random" &&
          "bg-[linear-gradient(135deg,oklch(0.93_0.005_90)_50%,oklch(0.13_0_0)_50%)] ring-white/20",
      )}
    />
  );
}

export function GameSetupForm({
  color,
  timeControl,
  onColorChange,
  onTimeControlChange,
  onStart,
  savedGame,
  onResume,
  onDiscard,
}: {
  color: ColorChoice;
  timeControl: TimeControl["id"];
  onColorChange: (color: ColorChoice) => void;
  onTimeControlChange: (id: TimeControl["id"]) => void;
  onStart: () => void;
  savedGame: RestoredGame | null;
  onResume: () => void;
  onDiscard: () => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      {savedGame && (
        <Panel aria-labelledby="resume-title" className="flex flex-col gap-3 p-4">
          <div className="flex items-start gap-3">
            <History aria-hidden className="mt-0.5 size-4 shrink-0 text-win" />
            <div className="min-w-0">
              <h2 id="resume-title" className="text-sm font-semibold">
                Unfinished game
              </h2>
              <p className="text-xs text-muted-foreground">
                {savedGame.record.moves.length} half-moves ·{" "}
                {TIME_CONTROLS.find((tc) => tc.id === savedGame.settings.timeControl)?.label}
                {savedGame.clock && " · clocks resume when you continue"}
              </p>
            </div>
          </div>
          <div className="flex gap-2">
            <Button type="button" onClick={onResume} className="flex-1">
              Resume
            </Button>
            <Button type="button" variant="outline" onClick={onDiscard} className="flex-1">
              Discard
            </Button>
          </div>
        </Panel>
      )}

      <Panel aria-labelledby="setup-title" className="flex flex-col">
        <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
          <h2 id="setup-title" className="text-sm font-semibold">
            New game
          </h2>
          <StatusTag>Local two-player</StatusTag>
        </div>

        <form
          className="flex flex-col gap-5 p-4"
          onSubmit={(event) => {
            event.preventDefault();
            onStart();
          }}
        >
          <p className="text-[13px] leading-relaxed text-muted-foreground">
            Both sides are played on this device. Online opponents and the engine are not available
            yet.
          </p>

          <fieldset>
            <legend className="mb-2 text-xs font-medium text-muted-foreground">
              Your side (bottom of the board)
            </legend>
            <div className="grid grid-cols-3 gap-2">
              {COLORS.map((option) => (
                <label
                  key={option.id}
                  className={cn(optionClass, "flex items-center justify-center gap-2 py-2.5")}
                >
                  <input
                    type="radio"
                    name="color"
                    value={option.id}
                    checked={color === option.id}
                    onChange={() => onColorChange(option.id)}
                    className="sr-only"
                  />
                  <Swatch color={option.id} />
                  <span className="text-[13px] font-medium">{option.label}</span>
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset>
            <legend className="mb-2 text-xs font-medium text-muted-foreground">Time control</legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-2">
              {TIME_CONTROLS.map((tc) => (
                <label
                  key={tc.id}
                  className={cn(optionClass, "flex flex-col items-center justify-center py-2.5")}
                >
                  <input
                    type="radio"
                    name="time-control"
                    value={tc.id}
                    checked={timeControl === tc.id}
                    onChange={() => onTimeControlChange(tc.id)}
                    className="sr-only"
                  />
                  <span className="font-mono text-sm font-medium tabular">{tc.label}</span>
                  <span className="text-[10px] tracking-wide text-subtle-foreground uppercase">
                    {tc.category}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <Button type="submit" size="lg" className="w-full">
            <Play aria-hidden />
            Start game
          </Button>
        </form>
      </Panel>
    </div>
  );
}
