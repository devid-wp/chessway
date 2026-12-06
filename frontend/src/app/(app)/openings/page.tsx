import { BookOpen, Lock } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/page/empty-state";
import { PageHeader } from "@/components/page/page-header";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { Button } from "@/components/ui/button";
import { Chessboard } from "@/features/chess/components/chessboard";

export const metadata: Metadata = { title: "Openings" };

/** ECO volume ranges: static reference data, not user data. */
const ECO_VOLUMES = [
  { code: "A", name: "Flank openings", examples: "English, Réti, Dutch" },
  { code: "B", name: "Semi-open games", examples: "Sicilian, Caro-Kann, Pirc" },
  { code: "C", name: "Open games & French", examples: "Ruy Lopez, Italian, French" },
  { code: "D", name: "Closed games", examples: "Queen's Gambit, Slav, Grünfeld" },
  { code: "E", name: "Indian defences", examples: "Nimzo-Indian, King's Indian" },
] as const;

/** Ruy Lopez after 3.Bb5 — the explorer preview position. */
const PREVIEW_POSITION = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3";

export default function OpeningsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Openings"
        title="Opening repertoire"
        description="Build a repertoire for each colour, explore lines with statistics, and drill them with spaced repetition."
        actions={
          <Button variant="outline" disabled>
            <Lock aria-hidden />
            New repertoire
          </Button>
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="flex flex-col gap-6">
          <div className="grid gap-4 md:grid-cols-2">
            {(["White", "Black"] as const).map((side) => (
              <Panel key={side} aria-labelledby={`rep-${side}`}>
                <div className="flex items-center gap-2.5 border-b px-4 py-3">
                  <span
                    aria-hidden
                    className={
                      side === "White"
                        ? "size-3 rounded-[2px] bg-[oklch(0.95_0.005_90)] ring-1 ring-black/30"
                        : "size-3 rounded-[2px] bg-[oklch(0.12_0_0)] ring-1 ring-white/25"
                    }
                  />
                  <h2 id={`rep-${side}`} className="text-sm font-semibold">
                    Repertoire as {side}
                  </h2>
                </div>
                <EmptyState
                  compact
                  icon={BookOpen}
                  title="No lines yet"
                  description={`Lines you add for ${side} will be listed here with their study progress.`}
                />
              </Panel>
            ))}
          </div>

          <Panel aria-labelledby="eco-title">
            <SectionHeader
              id="eco-title"
              title="ECO classification"
              description="The five volumes of the Encyclopaedia of Chess Openings"
              className="border-b px-4 py-3"
            />
            <ul className="divide-y">
              {ECO_VOLUMES.map((volume) => (
                <li key={volume.code} className="flex items-center gap-4 px-4 py-3">
                  <span className="w-16 shrink-0 font-mono text-xs whitespace-nowrap text-foreground">
                    {volume.code}00–{volume.code}99
                  </span>
                  <div className="min-w-0">
                    <p className="text-[13px] font-medium">{volume.name}</p>
                    <p className="truncate text-xs text-muted-foreground">{volume.examples}</p>
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <Panel aria-labelledby="explorer-title" className="flex flex-col gap-3 p-4">
          <SectionHeader
            id="explorer-title"
            title="Explorer"
            description="Move statistics are coming with the openings module"
          />
          <Chessboard
            fen={PREVIEW_POSITION}
            orientation="white"
            lastMove={{ from: "f1", to: "b5" }}
            label="Ruy Lopez after 1.e4 e5 2.Nf3 Nc6 3.Bb5"
          />
          <p className="font-mono text-xs text-muted-foreground">
            C60 · Ruy Lopez
            <span className="mt-1 block text-foreground">1.e4 e5 2.Nf3 Nc6 3.Bb5</span>
          </p>
        </Panel>
      </div>
    </div>
  );
}
