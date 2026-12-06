import { GraduationCap } from "lucide-react";
import type { Metadata } from "next";

import { StatusTag } from "@/components/page/status-tag";
import { EmptyState } from "@/components/page/empty-state";
import { PageHeader } from "@/components/page/page-header";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";

export const metadata: Metadata = { title: "Learn" };

const TRACKS = [
  {
    code: "T",
    name: "Tactics",
    description: "Forks, pins, skewers and the calculation behind them.",
    level: "All levels",
  },
  {
    code: "S",
    name: "Strategy",
    description: "Pawn structures, weak squares and piece activity.",
    level: "Intermediate",
  },
  {
    code: "E",
    name: "Endgames",
    description: "King and pawn, rook endgames and essential theoretical positions.",
    level: "All levels",
  },
  {
    code: "C",
    name: "Calculation",
    description: "Candidate moves, visualisation and blunder checks.",
    level: "Advanced",
  },
] as const;

export default function LearnPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Learn"
        title="Lessons"
        description="Short, structured lessons that build from fundamentals to advanced technique, each ending with practice positions."
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <Panel aria-labelledby="tracks-title">
          <SectionHeader
            id="tracks-title"
            title="Curriculum"
            description="Four tracks, planned for the training stage"
            className="border-b px-4 py-3"
          />
          <ul className="divide-y">
            {TRACKS.map((track) => (
              <li key={track.name} className="flex items-start gap-4 px-4 py-4">
                <span
                  aria-hidden
                  className="grid size-10 shrink-0 place-items-center rounded-md bg-surface-raised font-mono text-sm font-semibold text-foreground ring-1 ring-border ring-inset"
                >
                  {track.code}
                </span>
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold">{track.name}</h3>
                    <span className="text-xs text-subtle-foreground">{track.level}</span>
                  </div>
                  <p className="text-[13px] leading-relaxed text-muted-foreground">
                    {track.description}
                  </p>
                </div>
                <StatusTag className="hidden sm:inline-flex">Planned</StatusTag>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel aria-labelledby="in-progress-title">
          <SectionHeader
            id="in-progress-title"
            title="In progress"
            className="border-b px-4 py-3"
          />
          <EmptyState
            icon={GraduationCap}
            title="No lessons started"
            description="Lessons you start will show here with your progress, so you can pick up where you left off."
          />
        </Panel>
      </div>
    </div>
  );
}
