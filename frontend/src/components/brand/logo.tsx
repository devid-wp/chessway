import { siteConfig } from "@/config/site";
import { cn } from "@/lib/utils";

/** The Chessway mark: a 2×2 board fragment with the brand square in green. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className={cn("size-7 shrink-0", className)}>
      <rect width="24" height="24" rx="5" className="fill-surface-raised" />
      <rect x="5" y="5" width="7" height="7" rx="1" className="fill-board-light" />
      <rect x="12" y="12" width="7" height="7" rx="1" className="fill-board-light" />
      <rect x="12" y="5" width="7" height="7" rx="1" className="fill-muted-foreground" />
      <rect x="5" y="12" width="7" height="7" rx="1" className="fill-background" />
    </svg>
  );
}

export function Logo({ className, compact = false }: { className?: string; compact?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      <span
        className={cn(
          "text-[15px] leading-none font-semibold tracking-[-0.01em] text-foreground",
          compact && "sr-only",
        )}
      >
        {siteConfig.name}
      </span>
    </span>
  );
}
