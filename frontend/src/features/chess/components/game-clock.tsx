import { cn } from "@/lib/utils";

import { formatClock } from "../lib/clock";

export function GameClock({ ms, active, label }: { ms: number; active: boolean; label: string }) {
  const low = ms < 20_000;
  return (
    <span
      role="timer"
      aria-label={`${label} clock: ${formatClock(ms)}`}
      className={cn(
        "min-w-[5.5rem] rounded-[5px] px-3 py-1.5 text-right font-mono text-lg leading-none font-medium tabular ring-1 transition-colors ring-inset",
        active
          ? low
            ? "bg-loss/90 text-white ring-loss"
            : "bg-[oklch(0.92_0.01_120)] text-[oklch(0.16_0.01_160)] ring-white/40"
          : "bg-surface-raised text-muted-foreground ring-border",
        !active && ms === 0 && "text-loss",
      )}
    >
      {formatClock(ms)}
    </span>
  );
}
