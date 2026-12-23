/**
 * Horizontal bars with the label on the left and the value on the right: one series,
 * one colour, so no legend. Used for "missing values per column" and similar counts.
 */
export default function BarList({
  items,
  max,
  tone = "accent",
  format = (value) => value.toLocaleString(),
  empty = "Nothing to show.",
  limit = 8,
}: {
  items: { label: string; value: number; hint?: string }[];
  max?: number;
  tone?: "accent" | "fail" | "warn";
  format?: (value: number) => string;
  empty?: string;
  /** Show the largest few; the rest are summed up in one line. */
  limit?: number;
}) {
  const top = max ?? Math.max(1, ...items.map((item) => item.value));
  const fill = { accent: "bg-accent", fail: "bg-fail", warn: "bg-warn" }[tone];
  if (items.length === 0) return <p className="text-sm text-muted">{empty}</p>;
  const shown = items.slice(0, limit);
  const rest = items.slice(limit);
  return (
    <ul className="flex flex-col gap-1.5">
      {shown.map((item) => (
        <li
          key={item.label}
          className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 rounded px-1 py-0.5 hover:bg-canvas"
          title={item.hint ?? `${item.label}: ${format(item.value)}`}
        >
          <span className="truncate font-mono text-xs text-ink-2">{item.label}</span>
          <span className="h-2 rounded-full bg-canvas">
            <span
              className={`block h-2 rounded-full ${fill}`}
              style={{ width: item.value === 0 ? 0 : `max(4px, ${(item.value / top) * 100}%)` }}
            />
          </span>
          <span className="tabular text-right text-xs text-ink-2">{format(item.value)}</span>
        </li>
      ))}
      {rest.length > 0 && (
        <li className="px-1 pt-1 text-xs text-muted">
          and {rest.length} more column{rest.length === 1 ? "" : "s"} ({format(rest.reduce((sum, item) => sum + item.value, 0))} in all)
        </li>
      )}
    </ul>
  );
}
