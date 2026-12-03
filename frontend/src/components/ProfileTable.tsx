import type { ColumnProfile, ColumnType, DatasetProfile, NumericStats } from "@/lib/types";

const TYPE_STYLES: Record<ColumnType, string> = {
  numeric: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300",
  date: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300",
  identifier: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  categorical: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  boolean: "bg-teal-100 text-teal-800 dark:bg-teal-950 dark:text-teal-300",
  text: "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300",
  empty: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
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

function TypeBadge({ type }: { type: ColumnType }) {
  return (
    <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${TYPE_STYLES[type]}`}>
      {type}
    </span>
  );
}

/** Dataset-level summary: missing cells and how many columns of each type. */
function ProfileSummary({ profile }: { profile: DatasetProfile }) {
  const types = Object.entries(profile.type_counts) as [ColumnType, number][];
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-zinc-600 dark:text-zinc-400">
      <span>
        <strong className="font-medium text-zinc-800 dark:text-zinc-200">
          {profile.missing_cell_count.toLocaleString()}
        </strong>{" "}
        missing {profile.missing_cell_count === 1 ? "cell" : "cells"} (
        {formatPercent(profile.missing_cell_ratio)} of{" "}
        {(profile.row_count * profile.column_count).toLocaleString()})
      </span>
      <span className="flex flex-wrap items-center gap-1.5">
        {types.map(([type, count]) => (
          <span key={type} className="flex items-center gap-1">
            {count} <TypeBadge type={type} />
          </span>
        ))}
      </span>
    </div>
  );
}

function StatsLine({ stats }: { stats: NumericStats }) {
  const items: [string, number | null][] = [
    ["min", stats.min],
    ["Q1", stats.q1],
    ["median", stats.median],
    ["Q3", stats.q3],
    ["max", stats.max],
    ["mean", stats.mean],
    ["std", stats.std],
  ];
  return (
    <dl className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[11px] text-zinc-500">
      {items.map(([label, value]) =>
        value === null ? null : (
          <div key={label} className="flex gap-1">
            <dt className="text-zinc-400">{label}</dt>
            <dd className="text-zinc-700 dark:text-zinc-300">{formatNumber(value)}</dd>
          </div>
        ),
      )}
      <div className="text-zinc-400">({stats.count} values)</div>
    </dl>
  );
}

function ColumnRow({ column }: { column: ColumnProfile }) {
  return (
    <tr className="align-top">
      <td className="px-3 py-2 font-mono">{column.name}</td>
      <td className="px-3 py-2">
        <TypeBadge type={column.inferred_type} />
        {column.type_reason && (
          <p className="mt-1 max-w-64 text-[11px] leading-4 text-zinc-500">
            {column.type_reason}
          </p>
        )}
      </td>
      <td className="px-3 py-2 text-right tabular-nums">
        {column.missing_count}
        <span className="text-zinc-400"> ({formatPercent(column.missing_ratio)})</span>
      </td>
      <td className="px-3 py-2 text-right tabular-nums">{column.distinct_count}</td>
      <td className="max-w-72 px-3 py-2">
        {column.numeric_stats ? (
          <StatsLine stats={column.numeric_stats} />
        ) : (
          <span className="block truncate font-mono text-zinc-500">
            {column.sample_values.slice(0, 3).map(String).join(", ")}
          </span>
        )}
      </td>
    </tr>
  );
}

/** The dataset profile: a summary line, then one row per column. */
export default function ProfileTable({ profile }: { profile: DatasetProfile }) {
  return (
    <div className="flex flex-col gap-2">
      <ProfileSummary profile={profile} />
      <div className="overflow-x-auto rounded-md bg-white ring-1 ring-zinc-200 dark:bg-zinc-900 dark:ring-zinc-700">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 text-zinc-500 dark:border-zinc-700">
            <tr>
              <th className="px-3 py-2 font-medium">Column</th>
              <th className="px-3 py-2 font-medium">Type</th>
              <th className="px-3 py-2 text-right font-medium">Missing</th>
              <th className="px-3 py-2 text-right font-medium">Distinct</th>
              <th className="px-3 py-2 font-medium">Statistics / examples</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 text-zinc-700 dark:divide-zinc-800 dark:text-zinc-300">
            {profile.columns.map((column) => (
              <ColumnRow key={column.name} column={column} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
