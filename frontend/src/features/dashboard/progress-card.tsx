import { ChevronRight } from "lucide-react";
import Link from "next/link";

import { RankProgress } from "@/components/chess/rank-progress";

export function ProgressCard({
  label,
  detail,
  completed,
  total,
  unit,
  href,
}: {
  label: string;
  detail: string;
  completed: number;
  total: number;
  unit: string;
  href: string;
}) {
  return (
    <Link
      href={href}
      className="group flex flex-col gap-2.5 rounded-md px-4 py-3 transition-colors hover:bg-surface-raised/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[13px] font-medium">{label}</p>
          <p className="truncate text-xs text-muted-foreground">{detail}</p>
        </div>
        <span className="flex shrink-0 items-center gap-1 font-mono text-xs text-muted-foreground tabular">
          <span className="text-foreground">{completed}</span>/{total}
          <ChevronRight
            aria-hidden
            className="size-3.5 text-subtle-foreground transition-transform group-hover:translate-x-0.5"
          />
        </span>
      </div>
      <RankProgress
        value={completed}
        max={total}
        label={`${label}: ${completed} of ${total} ${unit}`}
      />
    </Link>
  );
}
