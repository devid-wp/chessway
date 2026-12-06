import { cn } from "@/lib/utils";

/** Chessway is independent; shown wherever Chess.com data appears. */
export function ChessComDisclaimer({ className }: { className?: string }) {
  return (
    <p className={cn("text-[11px] leading-relaxed text-subtle-foreground", className)}>
      Chessway is an independent product, not affiliated with or endorsed by Chess.com. Games are
      read from Chess.com&rsquo;s public Published-Data API; no Chess.com password is ever needed.
    </p>
  );
}
