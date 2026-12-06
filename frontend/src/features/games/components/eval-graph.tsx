"use client";

import { useRef } from "react";

import type { PositionEval } from "@/types/api";

import { whiteWinChance } from "../lib/evaluation";

const W = 400;
const H = 100;

/**
 * Win chance of White over the whole game, from the stored engine positions.
 * Clicking (or dragging) jumps to a move; the current ply is marked.
 */
export function EvalGraph({
  positions,
  ply,
  onSelect,
}: {
  positions: readonly PositionEval[];
  ply: number;
  onSelect: (ply: number) => void;
}) {
  const ref = useRef<SVGSVGElement>(null);
  const last = Math.max(1, positions.length - 1);
  const x = (index: number) => (index / last) * W;
  const y = (chance: number) => H - (chance / 100) * H;
  const points = positions.map((p, i) => [x(i), y(whiteWinChance(p))] as const);
  const line = points.map(([px, py]) => `${px.toFixed(1)},${py.toFixed(1)}`).join(" ");
  const area = `0,${H} ${line} ${W},${H}`;
  const current = points[Math.min(ply, points.length - 1)];

  function pick(clientX: number) {
    const box = ref.current?.getBoundingClientRect();
    if (!box || box.width === 0) return;
    const ratio = Math.min(1, Math.max(0, (clientX - box.left) / box.width));
    onSelect(Math.round(ratio * last));
  }

  return (
    <svg
      ref={ref}
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={`Evaluation graph over ${last} moves. Click to jump to a move.`}
      className="h-24 w-full cursor-pointer touch-none overflow-hidden rounded-lg bg-surface-raised"
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        pick(event.clientX);
      }}
      onPointerMove={(event) => {
        if (event.buttons) pick(event.clientX);
      }}
    >
      <polygon points={area} className="fill-foreground/15" />
      <line
        x1={0}
        x2={W}
        y1={H / 2}
        y2={H / 2}
        className="stroke-border-strong"
        strokeDasharray="4 4"
        vectorEffect="non-scaling-stroke"
      />
      <polyline
        points={line}
        fill="none"
        className="stroke-foreground"
        strokeWidth={1.5}
        vectorEffect="non-scaling-stroke"
      />
      {current && (
        <line
          x1={current[0]}
          x2={current[0]}
          y1={0}
          y2={H}
          className="stroke-muted-foreground"
          vectorEffect="non-scaling-stroke"
        />
      )}
    </svg>
  );
}
