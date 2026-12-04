import { cn } from "@/lib/utils";

/**
 * Progress drawn as a rank of eight squares (a–h), Chessway's chess-specific
 * replacement for a generic progress bar. Values are mapped onto 8 cells.
 */
export function RankProgress({
  value,
  max,
  label,
  className,
}: {
  value: number;
  max: number;
  label: string;
  className?: string;
}) {
  const ratio = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0;
  const filled = Math.round(ratio * 8);

  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value}
      className={cn("grid grid-cols-8 gap-1", className)}
    >
      {Array.from({ length: 8 }, (_, index) => (
        <span
          key={index}
          className={cn(
            "h-2 rounded-[2px]",
            index < filled
              ? index % 2 === 0
                ? "bg-primary"
                : "bg-[color-mix(in_oklch,var(--primary),white_12%)]"
              : "bg-surface-raised ring-1 ring-border ring-inset",
          )}
        />
      ))}
    </div>
  );
}
