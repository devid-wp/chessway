import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export type Tone = "neutral" | "win" | "warn" | "loss" | "info";

const TONES: Record<Tone, string> = {
  neutral: "bg-surface-raised text-muted-foreground ring-border",
  win: "bg-win/10 text-win ring-win/20",
  warn: "bg-draw/10 text-draw ring-draw/20",
  loss: "bg-loss/10 text-loss ring-loss/20",
  info: "bg-info/10 text-info ring-info/20",
};

/** Tinted semantic chip (10% fill): states such as "Analysis pending". */
export function StatusPill({
  tone = "neutral",
  dot = false,
  children,
  className,
}: {
  tone?: Tone;
  dot?: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1.5 rounded-md px-2 text-xs font-medium whitespace-nowrap ring-1 ring-inset",
        TONES[tone],
        className,
      )}
    >
      {dot && <span aria-hidden className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}
