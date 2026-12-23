import type { ColumnProfile, ColumnType, DatasetProfile, NumericStats } from "@/lib/types";
import { plural, ui } from "@/lib/ui";

const TYPE_NAMES: Record<ColumnType, string> = {
  numeric: "Number",
  date: "Date",
  identifier: "ID",
  categorical: "Category",
  boolean: "Yes / no",
  text: "Text",
  empty: "Empty",
};

function formatPercent(ratio: number): string {
  if (ratio === 0) return "0%";
  if (ratio < 0.01) return "<1%";
  return `${Math.round(ratio * 100)}%`;
}

/** Up to 2 decimals, with thousands separators: 103.568627 → "103.57". */
function formatNumber(value: number): string {
  return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function StatsLine({ stats }: { stats: NumericStats }) {
  const items: [string, number | null][] = [
    ["Lowest", stats.min],
    ["Q1", stats.q1],
    ["Median", stats.median],
    ["Q3", stats.q3],
    ["Highest", stats.max],
    ["Mean", stats.mean],
    ["Std. deviation", stats.std],
  ];
  return (
    <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
      {items.map(([label, value]) =>
        value === null ? null : (
          <div key={label} className="flex gap-1">
            <dt>{label}</dt>
            <dd className="tabular font-medium text-ink-2">{formatNumber(value)}</dd>
          </div>
        ),
      )}
    </dl>
  );
}

/** What the column holds, in one line: a range for numbers, examples for the rest. */
function contents({ numeric_stats: stats, sample_values: samples }: ColumnProfile): string {
  if (stats && stats.min !== null && stats.max !== null) {
    const mean = stats.mean === null ? "" : `, average ${formatNumber(stats.mean)}`;
    return `${formatNumber(stats.min)} to ${formatNumber(stats.max)}${mean}`;
  }
  return samples.slice(0, 3).map(String).join(", ") || "Nothing";
}

function ColumnItem({ column }: { column: ColumnProfile }) {
  return (
    <li className="grid gap-x-6 gap-y-1.5 px-4 py-3.5 sm:px-5 md:grid-cols-[minmax(0,1fr)_minmax(0,2.4fr)_9rem]">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="font-mono text-[13px] font-medium break-all text-ink">{column.name}</span>
        <span
          className={`rounded px-1.5 py-0.5 text-xs font-medium ${
            column.inferred_type === "empty" ? "bg-fail-soft text-fail" : "bg-accent-soft text-accent"
          }`}
        >
          {TYPE_NAMES[column.inferred_type]}
        </span>
      </div>
      <div className="min-w-0 text-sm text-ink-2">
        <p className="truncate">{contents(column)}</p>
        <details className="mt-1 text-xs text-muted">
          <summary className="w-fit cursor-pointer hover:text-ink">
            {plural(column.distinct_count, "different value")} · details
          </summary>
          {column.type_reason && <p className="mt-2">{column.type_reason}</p>}
          {column.numeric_stats && <StatsLine stats={column.numeric_stats} />}
        </details>
      </div>
      <p className={`text-sm md:text-right ${column.missing_count ? "font-medium text-warn" : "text-muted"}`}>
        {column.missing_count
          ? `${column.missing_count.toLocaleString()} empty (${formatPercent(column.missing_ratio)})`
          : "No empty cells"}
      </p>
    </li>
  );
}

/** The dataset profile, one entry per column. */
export default function ProfileTable({ profile }: { profile: DatasetProfile }) {
  return (
    <ul className={`${ui.panel} divide-y divide-line`}>
      {profile.columns.map((column) => (
        <ColumnItem key={column.name} column={column} />
      ))}
    </ul>
  );
}
