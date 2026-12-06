"use client";

import { Fragment } from "react";

import { cn } from "@/lib/utils";
import { fenAt } from "@/features/chess/lib/game-record";
import type { GameRecord } from "@/features/chess/lib/types";

import { parseMessage, type Inline } from "../lib/message-parse";
import { resolveMoveRef } from "../lib/move-refs";
import { VariationBlock, type BoardPreview } from "./variation-block";

/**
 * An assistant answer: paragraphs, lists and variation blocks. Moves written as "14...Qxd4"
 * become links to that position of the game, but only if the game really has that move.
 */
export function MessageContent({
  content,
  record,
  ply,
  previewFen,
  onGoToPly,
  onPreview,
}: {
  content: string;
  record: GameRecord;
  /** The position the question was asked about: variations are replayed from here. */
  ply: number;
  previewFen: string | null;
  onGoToPly: (ply: number) => void;
  onPreview: (preview: BoardPreview) => void;
}) {
  const blocks = parseMessage(content);
  const startFens = [fenAt(record, ply), ...(ply > 0 ? [fenAt(record, ply - 1)] : [])];

  const inline = (items: readonly Inline[]) =>
    items.map((item, index) => {
      switch (item.type) {
        case "bold":
          return (
            <strong key={index} className="font-semibold text-foreground">
              {item.text}
            </strong>
          );
        case "code":
          return (
            <code
              key={index}
              className="rounded bg-surface-raised px-1 py-0.5 font-mono text-[0.85em]"
            >
              {item.text}
            </code>
          );
        case "move": {
          const target = resolveMoveRef(item, record.moves, record.initialFen);
          return target === null ? (
            <span key={index} className="font-mono text-[0.95em]">
              {item.text}
            </span>
          ) : (
            <button
              key={index}
              type="button"
              onClick={() => onGoToPly(target)}
              title="Show this position on the board"
              className="rounded font-mono text-[0.95em] text-foreground underline decoration-border-strong decoration-dotted underline-offset-4 hover:decoration-foreground focus-visible:outline-2 focus-visible:outline-ring"
            >
              {item.text}
            </button>
          );
        }
        default:
          return <Fragment key={index}>{item.text}</Fragment>;
      }
    });

  return (
    <div className="flex flex-col gap-3 text-[15px] leading-relaxed">
      {blocks.map((block, index) => {
        switch (block.type) {
          case "variation":
            return (
              <VariationBlock
                key={index}
                body={block.body}
                startFens={startFens}
                previewFen={previewFen}
                onPreview={onPreview}
              />
            );
          case "list":
            return (
              <ul
                key={index}
                className="flex list-disc flex-col gap-1 pl-5 marker:text-subtle-foreground"
              >
                {block.items.map((item, i) => (
                  <li key={i}>{inline(item)}</li>
                ))}
              </ul>
            );
          case "code":
            return (
              <pre
                key={index}
                className={cn(
                  "overflow-x-auto rounded-lg bg-background/60 p-3 font-mono text-[13px]",
                )}
              >
                {block.text}
              </pre>
            );
          default:
            return <p key={index}>{inline(block.inlines)}</p>;
        }
      })}
    </div>
  );
}
