import { RankProgress } from "@/components/chess/rank-progress";
import { DemoBadge } from "@/components/page/demo-badge";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { DEMO_DAILY_PLAN, DEMO_PROGRESS } from "@/demo/dashboard";
import { ProgressCard } from "@/features/dashboard/progress-card";

export function LearningProgress() {
  const plan = DEMO_DAILY_PLAN;

  return (
    <Panel aria-labelledby="progress-title">
      <SectionHeader
        id="progress-title"
        title="Learning progress"
        action={<DemoBadge />}
        className="px-4 pt-4 pb-3"
      />

      <div className="mx-4 mb-2 rounded-md border bg-background/40 p-3.5">
        <div className="mb-3 flex items-end justify-between gap-3">
          <div>
            <p className="text-xs text-muted-foreground">Daily training</p>
            <p className="mt-1 font-mono text-xl leading-none font-medium tabular">
              {plan.completed}
              <span className="text-subtle-foreground">/{plan.total}</span>
              <span className="ml-1.5 font-sans text-xs font-normal text-muted-foreground">
                tasks
              </span>
            </p>
          </div>
          <p className="font-mono text-xs text-muted-foreground tabular">
            {plan.minutesTrained}/{plan.minutesGoal} min
          </p>
        </div>
        <RankProgress
          value={plan.completed}
          max={plan.total}
          label={`Daily training: ${plan.completed} of ${plan.total} tasks`}
        />
        <div
          aria-hidden
          className="mt-1.5 grid grid-cols-8 gap-1 font-mono text-[9px] text-subtle-foreground"
        >
          {["a", "b", "c", "d", "e", "f", "g", "h"].map((file) => (
            <span key={file} className="text-center">
              {file}
            </span>
          ))}
        </div>
      </div>

      <div className="flex flex-col pb-2">
        {DEMO_PROGRESS.map((item) => (
          <ProgressCard key={item.id} {...item} />
        ))}
      </div>
    </Panel>
  );
}
