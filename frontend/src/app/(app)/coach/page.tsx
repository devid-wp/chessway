import type { Metadata } from "next";
import { Suspense } from "react";

import { CoachView } from "@/features/coach/coach-view";

export const metadata: Metadata = { title: "AI Coach" };

export default function CoachPage() {
  // The selected game and move live in the URL (useSearchParams).
  return (
    <Suspense>
      <CoachView />
    </Suspense>
  );
}
