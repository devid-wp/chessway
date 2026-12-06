import type { Metadata } from "next";

import { PageHeader } from "@/components/page/page-header";
import { AnalysisBoard } from "@/features/analyze/analysis-board";

export const metadata: Metadata = { title: "Analyze" };

export default function AnalyzePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Analyze"
        title="Analysis board"
        description="Load a PGN or FEN, step through the moves, and try alternatives from any position. For engine evaluation of your own games, import them in My Games."
      />
      <AnalysisBoard />
    </div>
  );
}
