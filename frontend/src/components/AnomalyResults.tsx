import type { AnomalyMethod, AnomalyResult } from "@/lib/types";

const METHOD_INFO: Record<AnomalyMethod, { label: string; explain: (r: AnomalyResult) => string }> = {
  iqr: {
    label: "IQR (baseline)",
    explain: (r) =>
      `Flags values below Q1 − ${String(r.parameters.iqr_multiplier ?? 1.5)} × IQR or above Q3 + ${String(
        r.parameters.iqr_multiplier ?? 1.5,
      )} × IQR of their column.`,
  },
  isolation_forest: {
    label: "Isolation Forest",
    explain: (r) =>
      `Flags the ${Math.round(Number(r.parameters.contamination ?? 0.05) * 100)}% of values that random trees isolate fastest (fixed random seed, so results repeat).`,
  },
};

function formatNumber(value: number | null): string {
  return value === null ? "—" : value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function MethodCard({ result }: { result: AnomalyResult }) {
  const info = METHOD_INFO[result.method];
  const skipped = (result.parameters.skipped_columns ?? {}) as Record<string, string>;
  const isIqr = result.method === "iqr";

  return (
    <div className="flex flex-col gap-2 rounded-md bg-surface p-3 ring-1 ring-line">
      <div className="flex flex-wrap items-baseline gap-x-3">
        <span className="font-semibold text-ink">{info.label}</span>
        <span className="text-xs text-muted">
          {result.flag_count} unusual {result.flag_count === 1 ? "value" : "values"} found ·{" "}
          {result.columns_checked.length} column{result.columns_checked.length === 1 ? "" : "s"} checked
        </span>
      </div>
      <p className="text-xs text-muted">{info.explain(result)}</p>

      {Object.entries(skipped).map(([column, reason]) => (
        <p key={column} className="text-xs text-muted">
          Not scanned: <span className="font-mono">{column}</span> — {reason}.
        </p>
      ))}

      {result.flags.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-muted">
              <tr>
                <th className="py-1 pr-3 font-medium">Row</th>
                <th className="py-1 pr-3 font-medium">Record</th>
                <th className="py-1 pr-3 font-medium">Column</th>
                <th className="py-1 pr-3 text-right font-medium">Value</th>
                <th className="py-1 pr-3 text-right font-medium">{isIqr ? "Normal range" : "Score"}</th>
                <th className="py-1 font-medium">Why</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink-2">
              {result.flags.map((flag, index) => (
                <tr key={`${flag.row_number}-${flag.column}-${index}`} className="align-top">
                  <td className="py-1 pr-3 tabular-nums">{flag.row_number}</td>
                  <td className="py-1 pr-3 font-mono">{flag.record_id ?? "—"}</td>
                  <td className="py-1 pr-3 font-mono">{flag.column ?? "—"}</td>
                  <td className="py-1 pr-3 text-right font-mono">{formatNumber(flag.value)}</td>
                  <td className="py-1 pr-3 text-right font-mono text-muted">
                    {isIqr
                      ? `${formatNumber(flag.lower_bound)} – ${formatNumber(flag.upper_bound)}`
                      : formatNumber(flag.score)}
                  </td>
                  <td className="py-1">{flag.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {result.flags_truncated && (
            <p className="mt-1 text-xs text-muted">
              Showing the first {result.flags.length} of {result.flag_count}.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

/** Possible anomalies, shown apart from the quality checks: unusual is not the same as wrong. */
export default function AnomalyResults({ results }: { results: AnomalyResult[] }) {
  if (results.length === 0) return null;
  return (
    <section className="flex flex-col gap-3">
            <p className="rounded-md border border-warn/25 bg-warn-soft px-3 py-2 text-xs text-warn">
        {results[0].note} These values are unusual compared with the rest of their column;
        review them before treating them as mistakes.
      </p>
      {results.map((result) => (
        <MethodCard key={result.method} result={result} />
      ))}
    </section>
  );
}
