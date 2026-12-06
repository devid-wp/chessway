import { cn } from "@/lib/utils";

/** Small neutral label, e.g. "Planned" or "In development". */
export function StatusTag({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center rounded-[4px] bg-surface-raised px-1.5 font-mono text-[10px] tracking-[0.08em] text-muted-foreground uppercase ring-1 ring-border ring-inset",
        className,
      )}
    >
      {children}
    </span>
  );
}
