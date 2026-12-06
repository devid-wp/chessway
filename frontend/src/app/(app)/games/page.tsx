import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader } from "@/components/page/page-header";
import { GamesView } from "@/features/games/components/games-view";

export const metadata: Metadata = { title: "My Games" };

export default function GamesPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="My Games"
        description="Games imported from your Chess.com account, ready to review move by move."
      />
      {/* Filters live in the URL (useSearchParams), which needs a Suspense boundary. */}
      <Suspense>
        <GamesView />
      </Suspense>
    </div>
  );
}
