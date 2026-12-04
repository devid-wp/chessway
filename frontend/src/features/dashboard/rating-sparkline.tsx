/** Minimal rating line. Pure SVG, scaled to the series' own range. */
export function RatingSparkline({ values, label }: { values: readonly number[]; label: string }) {
  const width = 200;
  const height = 40;
  if (values.length < 2) return null;

  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const points = values.map((value, index) => {
    const x = (index / (values.length - 1)) * width;
    const y = height - 3 - ((value - min) / range) * (height - 6);
    return [x, y] as const;
  });
  const line = points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const last = points[points.length - 1] ?? [width, height / 2];

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={label}
      className="h-10 w-full overflow-visible"
    >
      <polygon points={`0,${height} ${line} ${width},${height}`} className="fill-primary/12" />
      <polyline
        points={line}
        fill="none"
        vectorEffect="non-scaling-stroke"
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
        className="stroke-win"
      />
      <circle cx={last[0]} cy={last[1]} r={2.5} className="fill-win" />
    </svg>
  );
}
