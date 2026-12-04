import type { Metadata } from "next";

import { PageHeader } from "@/components/page/page-header";
import { LocalGame } from "@/features/play/local-game";

export const metadata: Metadata = { title: "Play" };

export default function PlayPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Play"
        title="Local game"
        description="Play a full game of chess with two players on one device. Online play and engine opponents are not available yet."
      />
      <LocalGame />
    </div>
  );
}
