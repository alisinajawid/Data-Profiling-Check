/** Issue count across versions: one small line, the last point marked and labelled. */
export default function Sparkline({
  values,
  width = 88,
  height = 24,
  label,
}: {
  values: number[];
  width?: number;
  height?: number;
  label: string;
}) {
  if (values.length < 2) return null;
  const max = Math.max(1, ...values);
  const step = (width - 6) / (values.length - 1);
  const points = values.map((v, i) => [3 + i * step, 3 + (height - 6) * (1 - v / max)] as const);
  const [lx, ly] = points[points.length - 1];
  return (
    <svg width={width} height={height} role="img" aria-label={label}>
      <title>{label}</title>
      <polyline
        points={points.map(([x, y]) => `${x},${y}`).join(" ")}
        fill="none"
        stroke="var(--color-accent)"
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <circle cx={lx} cy={ly} r={2.5} fill="var(--color-accent)" stroke="var(--color-surface)" strokeWidth={1.5} />
    </svg>
  );
}
