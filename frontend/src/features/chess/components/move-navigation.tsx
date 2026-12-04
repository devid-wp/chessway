"use client";

import { ChevronFirst, ChevronLast, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";

/** First / previous / next / last controls, plus ← → Home End keyboard shortcuts. */
export function MoveNavigation({
  ply,
  total,
  onChange,
  keyboard = true,
}: {
  ply: number;
  total: number;
  onChange: (ply: number) => void;
  keyboard?: boolean;
}) {
  useEffect(() => {
    if (!keyboard) return;
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true'], [role='dialog']")) {
        return;
      }
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const next =
        event.key === "ArrowLeft"
          ? ply - 1
          : event.key === "ArrowRight"
            ? ply + 1
            : event.key === "Home"
              ? 0
              : event.key === "End"
                ? total
                : null;
      if (next === null) return;
      event.preventDefault();
      onChange(Math.min(total, Math.max(0, next)));
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [keyboard, ply, total, onChange]);

  const buttons = [
    { label: "First position", icon: ChevronFirst, target: 0, disabled: ply === 0 },
    { label: "Previous move", icon: ChevronLeft, target: ply - 1, disabled: ply === 0 },
    { label: "Next move", icon: ChevronRight, target: ply + 1, disabled: ply >= total },
    { label: "Last move", icon: ChevronLast, target: total, disabled: ply >= total },
  ];

  return (
    <div role="group" aria-label="Move navigation" className="grid grid-cols-4 gap-1">
      {buttons.map(({ label, icon: Icon, target, disabled }) => (
        <Button
          key={label}
          type="button"
          variant="outline"
          disabled={disabled}
          onClick={() => onChange(target)}
          aria-label={label}
          title={label}
          className="h-9"
        >
          <Icon aria-hidden className="size-4" />
        </Button>
      ))}
    </div>
  );
}
