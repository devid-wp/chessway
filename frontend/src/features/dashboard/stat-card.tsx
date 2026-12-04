import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function StatCard({
  label,
  value,
  unit,
  meta,
  children,
  footer,
  className,
}: {
  label: string;
  value: ReactNode;
  unit?: string;
  /** Short context next to the value, e.g. a rating delta. */
  meta?: ReactNode;
  /** Visualization slot. */
  children?: ReactNode;
  footer?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex min-w-0 flex-col gap-3 rounded-lg border bg-surface p-4 shadow-[inset_0_1px_0_oklch(1_0_0/3%)]",
        className,
      )}
    >
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="flex flex-1 flex-col gap-3">
        <div className="flex items-baseline gap-2">
          <span className="font-mono text-[26px] leading-none font-medium tracking-[-0.03em] tabular">
            {value}
          </span>
          {unit && <span className="text-xs text-muted-foreground">{unit}</span>}
          {meta && <span className="ml-auto text-xs">{meta}</span>}
        </div>
        {children && <div className="mt-auto">{children}</div>}
        {footer && (
          <div className="border-t pt-2.5 text-[11px] text-subtle-foreground">{footer}</div>
        )}
      </dd>
    </div>
  );
}
