import { RatingDelta, resultTone } from "@/components/chess/result-badge";
import { DemoBadge } from "@/components/page/demo-badge";
import { SectionHeader } from "@/components/page/section-header";
import { DEMO_RATING_HISTORY, DEMO_STATS } from "@/demo/dashboard";
import { RatingSparkline } from "@/features/dashboard/rating-sparkline";
import { StatCard } from "@/features/dashboard/stat-card";
import { cn } from "@/lib/utils";

const percent = (part: number, whole: number) => (whole > 0 ? (part / whole) * 100 : 0);

export function StatsOverview() {
  const { record } = DEMO_STATS;
  const total = record.win + record.draw + record.loss;
  const winRate = Math.round(percent(record.win, total));
  const categoryTotal = DEMO_STATS.gamesByCategory.reduce((sum, c) => sum + c.count, 0);

  return (
    <section aria-labelledby="stats-title" className="flex flex-col gap-3">
      <SectionHeader id="stats-title" title="Your chess" action={<DemoBadge />} />
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Current rating"
          value={DEMO_STATS.rating}
          meta={
            <span className="flex items-center gap-1 text-subtle-foreground">
              <RatingDelta value={DEMO_STATS.ratingChange30d} className="text-xs" /> 30d
            </span>
          }
          footer={<>Blitz · peak {DEMO_STATS.ratingPeak}</>}
        >
          <RatingSparkline
            values={DEMO_RATING_HISTORY}
            label={`Rating over the last ${DEMO_RATING_HISTORY.length} games`}
          />
        </StatCard>

        <StatCard
          label="Games played"
          value={DEMO_STATS.gamesPlayed}
          meta={
            <span className="text-subtle-foreground">+{DEMO_STATS.gamesThisMonth} this month</span>
          }
          footer={<>Across all time controls</>}
        >
          <ul className="flex flex-col gap-1.5">
            {DEMO_STATS.gamesByCategory.map((item) => (
              <li key={item.category} className="grid grid-cols-[52px_1fr_32px] items-center gap-2">
                <span className="text-[11px] text-muted-foreground">{item.category}</span>
                <span className="h-1.5 overflow-hidden rounded-full bg-surface-raised">
                  <span
                    className="block h-full rounded-full bg-muted-foreground/60"
                    style={{ width: `${percent(item.count, categoryTotal)}%` }}
                  />
                </span>
                <span className="text-right font-mono text-[11px] text-muted-foreground tabular">
                  {item.count}
                </span>
              </li>
            ))}
          </ul>
        </StatCard>

        <StatCard
          label="Win rate"
          value={`${winRate}%`}
          footer={
            <span className="flex gap-3 font-mono tabular">
              <span>
                <span className="text-win">W</span> {record.win}
              </span>
              <span>
                <span className="text-draw">D</span> {record.draw}
              </span>
              <span>
                <span className="text-loss">L</span> {record.loss}
              </span>
            </span>
          }
        >
          <div
            role="img"
            aria-label={`${record.win} wins, ${record.draw} draws, ${record.loss} losses`}
            className="flex h-2 gap-0.5 overflow-hidden rounded-full"
          >
            <span className="bg-win" style={{ width: `${percent(record.win, total)}%` }} />
            <span className="bg-draw" style={{ width: `${percent(record.draw, total)}%` }} />
            <span className="bg-loss" style={{ width: `${percent(record.loss, total)}%` }} />
          </div>
        </StatCard>

        <StatCard
          label="Current streak"
          value={DEMO_STATS.currentStreak}
          unit="wins"
          footer={<>Best streak · {DEMO_STATS.bestStreak} wins</>}
        >
          <ol aria-label="Last results, oldest first" className="flex gap-1">
            {DEMO_STATS.lastResults.map((result, index) => (
              <li
                key={index}
                title={result}
                className={cn(
                  "grid h-5 flex-1 place-items-center rounded-[3px] font-mono text-[10px] font-semibold ring-1 ring-inset",
                  resultTone[result],
                )}
              >
                <span aria-hidden>{result[0]?.toUpperCase()}</span>
                <span className="sr-only">{result}</span>
              </li>
            ))}
          </ol>
        </StatCard>
      </dl>
    </section>
  );
}
