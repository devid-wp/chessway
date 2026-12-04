import type { GameResult } from "@/demo/dashboard";
import { cn } from "@/lib/utils";

const LETTER: Record<GameResult, string> = { win: "W", draw: "D", loss: "L" };
const LABEL: Record<GameResult, string> = { win: "Win", draw: "Draw", loss: "Loss" };

export const resultTone: Record<GameResult, string> = {
  win: "bg-win/15 text-win ring-win/25",
  draw: "bg-draw/15 text-draw ring-draw/25",
  loss: "bg-loss/15 text-loss ring-loss/25",
};

export function ResultBadge({ result, className }: { result: GameResult; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex size-6 shrink-0 items-center justify-center rounded-[4px] font-mono text-[11px] font-semibold ring-1 ring-inset",
        resultTone[result],
        className,
      )}
    >
      <span aria-hidden>{LETTER[result]}</span>
      <span className="sr-only">{LABEL[result]}</span>
    </span>
  );
}

export function RatingDelta({ value, className }: { value: number; className?: string }) {
  const sign = value > 0 ? "+" : value < 0 ? "−" : "±";
  return (
    <span
      className={cn(
        "font-mono text-sm tabular",
        value > 0 ? "text-win" : value < 0 ? "text-loss" : "text-muted-foreground",
        className,
      )}
    >
      {sign}
      {Math.abs(value)}
    </span>
  );
}
