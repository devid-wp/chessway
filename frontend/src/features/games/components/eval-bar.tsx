import { cn } from "@/lib/utils";

const clamp = (chance: number) => Math.min(100, Math.max(0, chance));

/** Horizontal White-vs-Black bar for a win chance in percent (White's view). */
export function EvalBar({
  whiteChance,
  label,
  className,
}: {
  whiteChance: number;
  label: string;
  className?: string;
}) {
  return (
    <div
      role="img"
      aria-label={label}
      className={cn(
        "flex h-2 overflow-hidden rounded-full bg-surface-raised ring-1 ring-border",
        className,
      )}
    >
      <div
        className="h-full bg-foreground transition-[width] duration-200"
        style={{ width: `${clamp(whiteChance)}%` }}
      />
    </div>
  );
}

/** Vertical bar that sits beside the board; White fills from the side White starts on. */
export function VerticalEvalBar({
  whiteChance,
  label,
  reading,
  whiteAtBottom,
  className,
}: {
  whiteChance: number;
  label: string;
  /** Formatted score, e.g. "+1.45". */
  reading: string;
  whiteAtBottom: boolean;
  className?: string;
}) {
  return (
    <div
      role="img"
      aria-label={label}
      className={cn(
        "relative flex w-9 shrink-0 overflow-hidden rounded-lg bg-surface-raised ring-1 ring-border",
        whiteAtBottom ? "flex-col-reverse" : "flex-col",
        className,
      )}
    >
      <div
        className="bg-foreground transition-[height] duration-200"
        style={{ height: `${clamp(whiteChance)}%` }}
      />
      <span
        aria-hidden
        className={cn(
          "absolute inset-x-0 text-center font-mono text-[10px] leading-4 tracking-tighter text-white tabular mix-blend-difference",
          whiteAtBottom ? "bottom-1" : "top-1",
        )}
      >
        {reading}
      </span>
    </div>
  );
}
