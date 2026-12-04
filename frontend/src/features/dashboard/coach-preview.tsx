import { ArrowRight, MessagesSquare } from "lucide-react";
import Link from "next/link";

import { StatusTag } from "@/components/page/demo-badge";
import { Panel } from "@/components/page/panel";

const CAPABILITIES = [
  "Explains engine evaluations in plain language",
  "Points out recurring mistakes across your games",
  "Suggests what to train next",
] as const;

export function CoachPreview() {
  return (
    <Panel aria-labelledby="coach-preview-title" className="flex flex-col gap-4 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="grid size-8 place-items-center rounded-md bg-primary/15 ring-1 ring-primary/25 ring-inset">
            <MessagesSquare aria-hidden strokeWidth={1.75} className="size-4 text-win" />
          </span>
          <h2 id="coach-preview-title" className="text-sm font-semibold">
            AI Coach
          </h2>
        </div>
        <StatusTag>In development</StatusTag>
      </div>
      <p className="text-[13px] leading-relaxed text-muted-foreground">
        A coach that reads your analysed games and tells you <em>why</em> — not just which move was
        best.
      </p>
      <ul className="flex flex-col gap-2">
        {CAPABILITIES.map((item) => (
          <li key={item} className="flex items-start gap-2.5 text-[13px]">
            <span aria-hidden className="mt-1.5 size-1.5 shrink-0 rounded-[1px] bg-primary" />
            {item}
          </li>
        ))}
      </ul>
      <Link
        href="/coach"
        className="inline-flex items-center gap-1.5 self-start rounded text-xs font-medium text-win transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
      >
        See what&apos;s planned
        <ArrowRight aria-hidden className="size-3.5" />
      </Link>
    </Panel>
  );
}
