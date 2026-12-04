import { ArrowRight, Plus } from "lucide-react";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { DEMO_DAILY_PLAN, DEMO_PLAYER, DEMO_STATS } from "@/demo/dashboard";
import { cn } from "@/lib/utils";

export function WelcomePanel() {
  const remaining = DEMO_DAILY_PLAN.total - DEMO_DAILY_PLAN.completed;

  return (
    <section
      aria-labelledby="welcome-title"
      className="flex flex-col gap-5 md:flex-row md:items-end md:justify-between"
    >
      <div className="flex min-w-0 flex-col gap-2">
        <p className="font-mono text-[11px] tracking-[0.14em] text-subtle-foreground uppercase">
          Dashboard
        </p>
        <h1
          id="welcome-title"
          className="text-2xl font-semibold tracking-[-0.02em] text-balance sm:text-[28px]"
        >
          Welcome back, {DEMO_PLAYER.displayName}
        </h1>
        <p className="max-w-xl text-sm leading-relaxed text-muted-foreground">
          You&apos;re on a{" "}
          <span className="font-medium text-foreground">
            {DEMO_STATS.currentStreak}-game win streak
          </span>
          . {remaining} tasks remain in today&apos;s training plan — keep the momentum going.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Link href="/learn" className={cn(buttonVariants({ variant: "outline", size: "lg" }))}>
          Continue training
          <ArrowRight aria-hidden />
        </Link>
        <Link href="/play" className={cn(buttonVariants({ size: "lg" }), "pl-3.5")}>
          <Plus aria-hidden />
          Play a game
        </Link>
      </div>
    </section>
  );
}
