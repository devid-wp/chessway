import type { Metadata } from "next";

import { DEMO_RECENT_GAMES } from "@/demo/dashboard";
import { CoachPreview } from "@/features/dashboard/coach-preview";
import { LearningProgress } from "@/features/dashboard/learning-progress";
import { QuickActions } from "@/features/dashboard/quick-actions";
import { RecentGames } from "@/features/dashboard/recent-games";
import { StatsOverview } from "@/features/dashboard/stats-overview";
import { WelcomePanel } from "@/features/dashboard/welcome-panel";

export const metadata: Metadata = { title: "Dashboard" };

export default function DashboardPage() {
  return (
    <div className="flex flex-col gap-8">
      <WelcomePanel />
      <QuickActions />
      <StatsOverview />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_340px] xl:grid-cols-[minmax(0,1fr)_380px]">
        <RecentGames games={DEMO_RECENT_GAMES} />
        <div className="flex flex-col gap-4">
          <LearningProgress />
          <CoachPreview />
        </div>
      </div>
    </div>
  );
}
