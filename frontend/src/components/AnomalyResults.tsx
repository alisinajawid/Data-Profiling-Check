import type { AnomalyMethod, AnomalyResult } from "@/lib/types";
import { plural, ui } from "@/lib/ui";

const METHOD_INFO: Record<AnomalyMethod, { title: string; label: string; explain: (r: AnomalyResult) => string }> = {
  iqr: {
    title: "Far outside the normal range",
    label: "IQR",
    explain: (r) =>
      `Flags values below Q1 − ${String(r.parameters.iqr_multiplier ?? 1.5)} × IQR or above Q3 + ${String(
        r.parameters.iqr_multiplier ?? 1.5,
      )} × IQR of their column.`,
  },
  isolation_forest: {
    title: "Unusual combinations",
    label: "Isolation Forest",
    explain: (r) =>
      `Flags the ${Math.round(Number(r.parameters.contamination ?? 0.05) * 100)}% of values that random trees isolate fastest (fixed random seed, so results repeat).`,
  },
};

function formatNumber(value: number | null): string {
  return value === null ? "—" : value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

/** The normal range as a band and the value as a dot, on one scale. */
function RangeBar({ value, low, high }: { value: number; low: number; high: number }) {
  const min = Math.min(low, value);
  const span = Math.max(high, value) - min || 1;
  const at = (x: number) => ((x - min) / span) * 100;
  return (
    <span className="relative block h-3 w-full min-w-28" aria-hidden>
      <span className="absolute inset-x-0 top-[5px] h-0.5 rounded bg-line" />
      <span
        className="absolute top-[3px] h-1.5 rounded-full bg-pass/60"
        style={{ left: `min(${at(low)}%, calc(100% - 6px))`, width: `max(6px, ${at(high) - at(low)}%)` }}
      />
      <span
        className="absolute top-0 h-3 w-3 -translate-x-1/2 rounded-full border-2 border-surface bg-warn"
        style={{ left: `clamp(6px, ${at(value)}%, calc(100% - 6px))` }}
      />
    </span>
  );
}

function MethodCard({ result }: { result: AnomalyResult }) {
  const info = METHOD_INFO[result.method];
  const skipped = (result.parameters.skipped_columns ?? {}) as Record<string, string>;
  const isIqr = result.method === "iqr";
  const cell = "py-3 pr-4";

  return (
    <section className={`${ui.panel} overflow-hidden`}>
      <div className="px-5 py-4">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h2 className="text-lg font-semibold text-ink">{info.title}</h2>
          <span className="text-sm text-muted sm:ml-auto">
            {plural(result.flag_count, "value")} · {plural(result.columns_checked.length, "column")} checked
          </span>
        </div>
        <p className="mt-0.5 text-sm text-muted">
          Method: {info.label}. {info.explain(result)}
        </p>
        {Object.entries(skipped).map(([column, reason]) => (
          <p key={column} className="mt-1 text-sm text-muted">
            Not scanned: <span className="font-mono text-[13px]">{column}</span> ({reason}).
          </p>
        ))}
      </div>

      {result.flags.length > 0 && (
        <div className="overflow-x-auto border-t border-line">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="border-b border-line text-[13px] text-muted">
              <tr>
                <th className="py-2 pr-4 pl-5 font-medium">Row</th>
                <th className="py-2 pr-4 font-medium">Record</th>
                <th className="py-2 pr-4 font-medium">Column</th>
                <th className="py-2 pr-4 text-right font-medium">Value</th>
                <th className={`py-2 pr-5 font-medium ${isIqr ? "w-2/5" : ""}`}>{isIqr ? "Compared with the normal range" : "Why"}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink-2">
              {result.flags.map((flag, index) => (
                <tr key={`${flag.row_number}-${flag.column}-${index}`} className="align-top">
                  <td className={`${cell} tabular pl-5 font-medium text-ink`}>{flag.row_number}</td>
                  <td className={`${cell} font-mono text-[13px]`}>{flag.record_id ?? "—"}</td>
                  <td className={`${cell} font-mono text-[13px]`}>{flag.column ?? "—"}</td>
                  <td className={`${cell} tabular text-right font-semibold text-warn`}>{formatNumber(flag.value)}</td>
                  <td className="py-3 pr-5">
                    {isIqr && flag.value !== null && flag.lower_bound !== null && flag.upper_bound !== null ? (
                      <span className="flex flex-col gap-1.5" title={flag.reason}>
                        <RangeBar value={flag.value} low={flag.lower_bound} high={flag.upper_bound} />
                        <span className="tabular text-[13px] text-muted">
                          normal is {formatNumber(flag.lower_bound)} to {formatNumber(flag.upper_bound)}
                        </span>
                      </span>
                    ) : (
                      flag.reason
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {result.flags_truncated && (
            <p className="border-t border-line px-5 py-2.5 text-[13px] text-muted">
              Showing the first {result.flags.length} of {result.flag_count}.
            </p>
          )}
        </div>
      )}
    </section>
  );
}

/** Possible anomalies, shown apart from the quality checks: unusual is not the same as wrong. */
export default function AnomalyResults({ results }: { results: AnomalyResult[] }) {
  // A value flagged by both methods counts once.
  const total = new Set(results.flatMap((r) => r.flags.map((f) => `${f.row_number}|${f.column}`))).size;
  return (
    <div className="flex flex-col gap-6">
      <section className={`${ui.panel} p-5 sm:p-6`}>
        <h2 className="text-xl font-semibold tracking-tight text-ink">
          {total ? `${plural(total, "unusual value")} to look at` : "No unusual values"}
        </h2>
        <p className="mt-1 max-w-3xl text-[15px] text-ink-2">
          {total
            ? "These numbers are far from the rest of their column. Unusual does not mean wrong: a very large order can be real. Nothing here is changed for you."
            : "Every number is close to the rest of its column."}
        </p>
      </section>
      {results.map((result) => (
        <MethodCard key={result.method} result={result} />
      ))}
    </div>
  );
}
