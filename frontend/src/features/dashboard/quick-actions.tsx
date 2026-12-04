import { Microscope, Puzzle, Swords } from "lucide-react";

import { QuickAction } from "@/features/dashboard/quick-action";

export function QuickActions() {
  return (
    <section aria-label="Quick actions" className="grid gap-3 md:grid-cols-3">
      <QuickAction
        href="/play"
        icon={Swords}
        title="Play chess"
        description="Challenge a player, the engine, or a friend."
        meta="Blitz · Rapid · Classical"
      />
      <QuickAction
        href="/analyze"
        icon={Microscope}
        title="Analyze a game"
        description="Paste a PGN and review it move by move."
        meta="PGN · FEN"
      />
      <QuickAction
        href="/puzzles"
        icon={Puzzle}
        title="Solve puzzles"
        description="Rated tactics matched to your level."
        meta="Daily set · Themes"
      />
    </section>
  );
}
