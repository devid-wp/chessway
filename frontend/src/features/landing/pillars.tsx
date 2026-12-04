import { Badge } from "@/components/ui/badge";

const PILLARS = [
  {
    title: "Play",
    body: "Online games and matches against engines and AI opponents, on any screen.",
  },
  {
    title: "Analyze",
    body: "Stockfish-powered review of every game, with your Chess.com history imported.",
  },
  {
    title: "Improve",
    body: "Puzzles, opening repertoires and an AI coach that explains the why.",
  },
] as const;

export function Pillars() {
  return (
    <ol className="grid gap-px overflow-hidden rounded-xl border bg-border sm:grid-cols-3">
      {PILLARS.map((pillar, index) => (
        <li key={pillar.title} className="flex flex-col gap-3 bg-card p-6">
          <div className="flex items-center justify-between">
            <span className="font-mono text-xs text-muted-foreground">0{index + 1}</span>
            <Badge variant="outline">In development</Badge>
          </div>
          <h2 className="font-heading text-3xl">{pillar.title}</h2>
          <p className="text-sm leading-relaxed text-muted-foreground">{pillar.body}</p>
        </li>
      ))}
    </ol>
  );
}
