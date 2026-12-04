import { cn } from "@/lib/utils";

/** Marks UI that is rendered from `src/demo/` rather than the API. */
export function DemoBadge({ className }: { className?: string }) {
  return (
    <span
      title="Sample data for design purposes — not loaded from your account"
      className={cn(
        "inline-flex h-5 items-center rounded-[4px] border border-dashed border-draw/40 px-1.5 font-mono text-[10px] tracking-[0.08em] text-draw uppercase",
        className,
      )}
    >
      Demo data
    </span>
  );
}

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
