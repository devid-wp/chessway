import { cn } from "@/lib/utils";

/** A game result from one player's point of view. */
export type GameResult = "win" | "draw" | "loss";

const LABEL: Record<GameResult, string> = { win: "Win", draw: "Draw", loss: "Loss" };

export const resultTone: Record<GameResult, string> = {
  win: "bg-win/10 text-win ring-win/20",
  draw: "bg-surface-raised text-muted-foreground ring-border",
  loss: "bg-loss/10 text-loss ring-loss/20",
};

export function ResultBadge({ result, className }: { result: GameResult; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 w-12 shrink-0 items-center justify-center rounded-md text-xs font-medium ring-1 ring-inset",
        resultTone[result],
        className,
      )}
    >
      {LABEL[result]}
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
