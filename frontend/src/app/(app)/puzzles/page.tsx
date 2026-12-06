import { Puzzle } from "lucide-react";
import type { Metadata } from "next";

import { StatusTag } from "@/components/page/status-tag";
import { EmptyState } from "@/components/page/empty-state";
import { PageHeader } from "@/components/page/page-header";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { Chessboard } from "@/features/chess/components/chessboard";
import { DEFAULT_POSITION } from "@/features/chess/lib/game-record";

export const metadata: Metadata = { title: "Puzzles" };

const MODES = [
  { name: "Daily set", description: "Twenty puzzles picked for your level" },
  { name: "Rated", description: "Endless puzzles that move your puzzle rating" },
  { name: "Themes", description: "Drill a single motif until it sticks" },
  { name: "Streak", description: "Unrated run — one mistake ends it" },
] as const;

const THEMES = [
  "Fork",
  "Pin",
  "Skewer",
  "Discovered attack",
  "Deflection",
  "Back-rank mate",
  "Mate in 2",
  "Endgame",
] as const;

export default function PuzzlesPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Puzzles"
        title="Tactics trainer"
        description="Rated puzzles drawn from real games, grouped by theme so you can train what you miss."
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="mx-auto w-full max-w-[min(100%,560px)] lg:mx-0 lg:max-w-[min(100%,calc(100dvh-200px))]">
          <Chessboard
            fen={DEFAULT_POSITION}
            orientation="white"
            label="Puzzle board"
            overlay={
              <div className="rounded-lg border bg-surface/95 shadow-xl">
                <EmptyState
                  compact
                  icon={Puzzle}
                  title="The puzzle trainer isn't ready yet"
                  description="Puzzles will appear here with a rating, a theme and step-by-step solutions."
                />
              </div>
            }
          />
        </div>
        <div className="flex flex-col gap-4">
          <Panel className="grid grid-cols-2 divide-x">
            <div className="p-4">
              <p className="text-xs text-muted-foreground">Puzzle rating</p>
              <p className="mt-1.5 font-mono text-2xl leading-none text-subtle-foreground">—</p>
            </div>
            <div className="p-4">
              <p className="text-xs text-muted-foreground">Solved</p>
              <p className="mt-1.5 font-mono text-2xl leading-none text-subtle-foreground">—</p>
            </div>
          </Panel>

          <Panel aria-labelledby="modes-title">
            <SectionHeader
              id="modes-title"
              title="Modes"
              action={<StatusTag>Soon</StatusTag>}
              className="border-b px-4 py-3"
            />
            <ul className="divide-y">
              {MODES.map((mode) => (
                <li key={mode.name} className="px-4 py-3">
                  <p className="text-[13px] font-medium">{mode.name}</p>
                  <p className="text-xs text-muted-foreground">{mode.description}</p>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel aria-labelledby="themes-title" className="p-4">
            <SectionHeader id="themes-title" title="Themes" className="mb-3" />
            <ul className="flex flex-wrap gap-1.5">
              {THEMES.map((theme) => (
                <li
                  key={theme}
                  className="rounded-[5px] border bg-background/40 px-2 py-1 text-xs text-muted-foreground"
                >
                  {theme}
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  );
}
