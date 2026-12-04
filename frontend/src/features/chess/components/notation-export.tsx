"use client";

import { Check, Copy, Download } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Clipboard API needs a secure context; fall back to a hidden textarea.
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={async () => {
        setState((await copyText(text)) ? "copied" : "failed");
        window.setTimeout(() => setState("idle"), 1600);
      }}
      aria-label={`Copy ${label}`}
    >
      {state === "copied" ? <Check aria-hidden className="text-win" /> : <Copy aria-hidden />}
      <span aria-live="polite">
        {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : `Copy ${label}`}
      </span>
    </Button>
  );
}

/** Current FEN and full-game PGN with copy and download actions. */
export function NotationExport({
  fen,
  pgn,
  fileName = "chessway-game.pgn",
  className,
}: {
  fen: string;
  pgn: string;
  fileName?: string;
  className?: string;
}) {
  function download() {
    const url = URL.createObjectURL(new Blob([pgn], { type: "application/x-chess-pgn" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between gap-2">
          <label htmlFor="export-fen" className="text-xs text-muted-foreground">
            FEN · current position
          </label>
          <CopyButton text={fen} label="FEN" />
        </div>
        <input
          id="export-fen"
          readOnly
          value={fen}
          onFocus={(event) => event.currentTarget.select()}
          className="h-8 w-full rounded-md border bg-background/50 px-2.5 font-mono text-[11px] text-muted-foreground"
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between gap-2">
          <label htmlFor="export-pgn" className="text-xs text-muted-foreground">
            PGN · full game
          </label>
          <div className="flex gap-1.5">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={download}
              aria-label="Download PGN"
              title="Download PGN"
            >
              <Download aria-hidden />
            </Button>
            <CopyButton text={pgn} label="PGN" />
          </div>
        </div>
        <textarea
          id="export-pgn"
          readOnly
          rows={4}
          value={pgn}
          onFocus={(event) => event.currentTarget.select()}
          className="w-full resize-y rounded-md border bg-background/50 px-2.5 py-2 font-mono text-[11px] leading-relaxed text-muted-foreground"
        />
      </div>
    </div>
  );
}
