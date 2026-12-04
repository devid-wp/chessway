import { ArrowUp, MessagesSquare } from "lucide-react";
import type { Metadata } from "next";

import { StatusTag } from "@/components/page/demo-badge";
import { EmptyState } from "@/components/page/empty-state";
import { PageHeader } from "@/components/page/page-header";
import { Panel } from "@/components/page/panel";
import { SectionHeader } from "@/components/page/section-header";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "AI Coach" };

const EXAMPLE_QUESTIONS = [
  "Why was my 18th move a mistake?",
  "What plan should I follow in this structure?",
  "Which tactics do I miss most often?",
] as const;

const STEPS = [
  { title: "Analyse", body: "Stockfish reviews your game and marks critical moments." },
  { title: "Explain", body: "The coach turns evaluations into plain-language reasoning." },
  { title: "Train", body: "You get puzzles and lessons that target the weaknesses found." },
] as const;

export default function CoachPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="AI Coach"
        title="Your chess coach"
        description="Ask questions about your games and get explanations grounded in engine analysis."
        actions={<StatusTag>In development</StatusTag>}
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Panel aria-label="Coach conversation" className="flex min-h-[460px] flex-col">
          <div className="flex flex-1 items-center justify-center">
            <EmptyState
              icon={MessagesSquare}
              title="The coach isn't available yet"
              description="Once analysis is in place, you'll be able to open any game here and ask the coach about it."
            />
          </div>
          <div className="flex flex-col gap-3 border-t p-3 sm:p-4">
            <ul aria-label="Example questions" className="flex flex-wrap gap-1.5">
              {EXAMPLE_QUESTIONS.map((question) => (
                <li
                  key={question}
                  className="rounded-full border border-dashed px-3 py-1 text-xs text-subtle-foreground"
                >
                  {question}
                </li>
              ))}
            </ul>
            <form className="flex items-end gap-2 rounded-md border bg-background/50 p-2">
              <label htmlFor="coach-message" className="sr-only">
                Message
              </label>
              <textarea
                id="coach-message"
                rows={1}
                disabled
                placeholder="Ask about a game…"
                className="min-h-9 flex-1 resize-none bg-transparent px-2 py-2 text-sm placeholder:text-subtle-foreground focus:outline-none disabled:cursor-not-allowed"
              />
              <Button type="button" size="icon-lg" disabled aria-label="Send message">
                <ArrowUp aria-hidden />
              </Button>
            </form>
          </div>
        </Panel>

        <Panel aria-labelledby="how-title" className="p-4">
          <SectionHeader id="how-title" title="How it will work" className="mb-4" />
          <ol className="flex flex-col gap-4">
            {STEPS.map((step, index) => (
              <li key={step.title} className="flex gap-3">
                <span className="grid size-6 shrink-0 place-items-center rounded-[4px] bg-surface-raised font-mono text-[11px] text-muted-foreground ring-1 ring-border ring-inset">
                  {index + 1}
                </span>
                <div>
                  <p className="text-[13px] font-medium">{step.title}</p>
                  <p className="text-xs leading-relaxed text-muted-foreground">{step.body}</p>
                </div>
              </li>
            ))}
          </ol>
        </Panel>
      </div>
    </div>
  );
}
