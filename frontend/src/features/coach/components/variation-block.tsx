"use client";

import { TriangleAlert } from "lucide-react";

import { cn } from "@/lib/utils";

import { parseVariation, playVariation } from "../lib/variation";

export interface BoardPreview {
  fen: string;
  label: string;
  lastMove: { from: string; to: string } | null;
}

/**
 * One variation from a coach answer. It is replayed with the rules engine: a line that is
 * legal is shown with clickable moves (each shows its position on the board); a line that
 * is not legal from the position discussed is shown muted and flagged, never as fact.
 */
export function VariationBlock({
  body,
  startFens,
  previewFen,
  onPreview,
}: {
  body: string;
  startFens: readonly string[];
  previewFen: string | null;
  onPreview: (preview: BoardPreview) => void;
}) {
  const { label, sans } = parseVariation(body);
  const result = playVariation(startFens, sans);

  return (
    <figure className="rounded-lg border bg-background/60 px-3.5 py-3">
      {label && (
        <figcaption className="mb-1.5 text-xs font-medium tracking-wide text-subtle-foreground uppercase">
          {label}
        </figcaption>
      )}
      {result === null ? (
        <p className="font-mono text-[13px] break-words text-muted-foreground">{body}</p>
      ) : (
        <>
          <ol
            aria-label={label ?? "Variation"}
            className={cn("flex flex-wrap gap-x-1 gap-y-1", !result.ok && "opacity-70")}
          >
            {result.steps.map((step, index) => {
              const active = previewFen === step.fen;
              // Numbers on White's moves, and on the first move whoever plays it.
              const showLabel = index === 0 || !step.label.endsWith("...");
              return (
                <li key={`${index}-${step.san}`}>
                  <button
                    type="button"
                    onClick={() =>
                      onPreview({
                        fen: step.fen,
                        label: `${step.label}${step.san}`,
                        lastMove: { from: step.from, to: step.to },
                      })
                    }
                    aria-pressed={active}
                    className={cn(
                      "rounded-md px-1.5 py-0.5 font-mono text-[13px] transition-colors",
                      "focus-visible:outline-2 focus-visible:outline-ring",
                      active
                        ? "bg-surface-raised text-foreground ring-1 ring-border-strong"
                        : "text-foreground/90 hover:bg-surface-raised",
                    )}
                  >
                    {showLabel && <span className="mr-1 text-subtle-foreground">{step.label}</span>}
                    {step.san}
                  </button>
                </li>
              );
            })}
          </ol>
          {!result.ok && (
            <p
              aria-label="Moves that could not be verified"
              className="mt-1 font-mono text-[13px] text-muted-foreground"
            >
              {sans.slice(result.steps.length).map((san, index) => (
                <span
                  key={`${index}-${san}`}
                  className={cn("mr-1.5", index === 0 && "text-draw line-through")}
                >
                  {san}
                </span>
              ))}
            </p>
          )}
          {!result.ok && (
            <p className="mt-2 flex items-start gap-1.5 text-[13px] text-draw">
              <TriangleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />
              <span>
                Couldn&rsquo;t verify this line:{" "}
                <span className="font-mono">{result.failedSan}</span> isn&rsquo;t legal here. Treat
                the rest with caution.
              </span>
            </p>
          )}
        </>
      )}
    </figure>
  );
}
