import type { CheckResult, QualityDimension } from "@/lib/types";

export const DIMENSIONS: { key: QualityDimension; label: string; meaning: string }[] = [
  { key: "completeness", label: "Completeness", meaning: "Required values are present" },
  { key: "uniqueness", label: "Uniqueness", meaning: "No repeated keys or rows" },
  { key: "validity", label: "Validity", meaning: "Values have the right type, range and format" },
  { key: "consistency", label: "Consistency", meaning: "Related fields agree with each other" },
];

/** One stacked bar per quality dimension: checks passed, failed and skipped. */
export default function CheckBars({ checks }: { checks: CheckResult[] }) {
  const rows = DIMENSIONS.map((d) => {
    const group = checks.filter((c) => c.dimension === d.key);
    return {
      ...d,
      passed: group.filter((c) => c.status === "passed").length,
      failed: group.filter((c) => c.status === "failed").length,
      skipped: group.filter((c) => c.status === "skipped").length,
      total: group.length,
    };
  }).filter((row) => row.total > 0);
  const most = Math.max(1, ...rows.map((r) => r.total));

  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col gap-2.5">
        {rows.map((row) => (
          <li
            key={row.key}
            className="grid grid-cols-[minmax(0,8rem)_1fr_auto] items-center gap-3"
            title={`${row.label}: ${row.passed} passed, ${row.failed} failed, ${row.skipped} skipped`}
          >
            <span className="text-sm text-ink-2">{row.label}</span>
            <span className="flex h-2.5 gap-[2px] overflow-hidden rounded-full" style={{ width: `${(row.total / most) * 100}%` }}>
              {row.failed > 0 && <span className="h-full bg-fail" style={{ flex: row.failed }} />}
              {row.passed > 0 && <span className="h-full bg-pass" style={{ flex: row.passed }} />}
              {row.skipped > 0 && <span className="h-full bg-line-strong" style={{ flex: row.skipped }} />}
            </span>
            <span className="tabular text-right text-xs text-ink-2">
              {row.failed > 0 ? <span className="text-fail">{row.failed} failed</span> : "all passed"}
            </span>
          </li>
        ))}
      </ul>
      <Legend
        items={[
          { label: "Failed", className: "bg-fail" },
          { label: "Passed", className: "bg-pass" },
          { label: "Skipped", className: "bg-line-strong" },
        ]}
      />
    </div>
  );
}

export function Legend({ items }: { items: { label: string; className: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
      {items.map((item) => (
        <li key={item.label} className="inline-flex items-center gap-1.5">
          <span className={`h-2.5 w-2.5 rounded-sm ${item.className}`} aria-hidden />
          {item.label}
        </li>
      ))}
    </ul>
  );
}
