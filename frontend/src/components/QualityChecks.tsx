import type { CheckResult, CheckStatus, QualityDimension, ReportSummary } from "@/lib/types";

const DIMENSIONS: { key: QualityDimension; label: string; meaning: string }[] = [
  { key: "completeness", label: "Completeness", meaning: "Required values are present" },
  { key: "uniqueness", label: "Uniqueness", meaning: "No repeated keys or rows" },
  { key: "validity", label: "Validity", meaning: "Values have the right type, range and format" },
  { key: "consistency", label: "Consistency", meaning: "Related fields agree with each other" },
];

const STATUS_STYLES: Record<CheckStatus, string> = {
  failed: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
  passed: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  skipped: "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400",
};

function StatusBadge({ status }: { status: CheckStatus }) {
  return (
    <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${STATUS_STYLES[status]}`}>
      {status}
    </span>
  );
}

function CheckCard({ check }: { check: CheckResult }) {
  return (
    <div className="flex flex-col gap-2 rounded-md bg-white p-3 ring-1 ring-zinc-200 dark:bg-zinc-900 dark:ring-zinc-700">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={check.status} />
        <span className="text-zinc-800 dark:text-zinc-200">{check.rule}</span>
        <span className="ml-auto font-mono text-[11px] text-zinc-400">{check.check_id}</span>
      </div>
      {check.status !== "skipped" && (
        <p className="text-xs text-zinc-500">
          {check.failed_count === 0
            ? `All ${check.evaluated_count.toLocaleString()} checked values passed.`
            : `${check.failed_count.toLocaleString()} of ${check.evaluated_count.toLocaleString()} failed.`}
        </p>
      )}
      {check.message && <p className="text-xs text-zinc-500">{check.message}</p>}

      {check.evidence.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-zinc-500">
              <tr>
                <th className="py-1 pr-3 font-medium">Row</th>
                <th className="py-1 pr-3 font-medium">Record</th>
                <th className="py-1 pr-3 font-medium">Value</th>
                <th className="py-1 font-medium">Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 text-zinc-700 dark:divide-zinc-800 dark:text-zinc-300">
              {check.evidence.map((item, index) => (
                <tr key={`${item.row_number}-${index}`} className="align-top">
                  <td className="py-1 pr-3 tabular-nums">{item.row_number}</td>
                  <td className="py-1 pr-3 font-mono">{item.record_id ?? "—"}</td>
                  <td className="py-1 pr-3 font-mono">
                    {item.value === null ? <span className="text-zinc-400">(blank)</span> : String(item.value)}
                  </td>
                  <td className="py-1">{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {check.evidence_truncated && (
            <p className="mt-1 text-xs text-zinc-500">
              Showing the first {check.evidence.length} of {check.failed_count.toLocaleString()}.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

/** Quality findings grouped by dimension. Rule violations only; anomalies are shown separately. */
export default function QualityChecks({
  checks,
  summary,
}: {
  checks: CheckResult[];
  summary: ReportSummary;
}) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h3 className="font-medium text-zinc-900 dark:text-zinc-100">Quality checks</h3>
        <p className="text-xs text-zinc-600 dark:text-zinc-400">
          {summary.checks_run} run · {summary.checks_failed} failed · {summary.checks_skipped} skipped ·{" "}
          <strong className="font-medium">{summary.quality_issue_count} issue(s)</strong>
        </p>
      </div>

      {DIMENSIONS.map(({ key, label, meaning }) => {
        const group = checks.filter((check) => check.dimension === key);
        if (group.length === 0) return null;
        const failed = group.filter((check) => check.status === "failed").length;
        return (
          <div key={key} className="flex flex-col gap-2">
            <p className="text-xs text-zinc-600 dark:text-zinc-400">
              <span className="font-medium text-zinc-800 dark:text-zinc-200">{label}</span> — {meaning}
              {failed > 0 && <span className="text-red-600"> · {failed} failed</span>}
            </p>
            {/* Failed checks first, so problems are seen before passes. */}
            {[...group]
              .sort((a, b) => Number(b.status === "failed") - Number(a.status === "failed"))
              .map((check, index) => (
                <CheckCard key={`${check.check_id}-${check.column}-${index}`} check={check} />
              ))}
          </div>
        );
      })}
    </section>
  );
}
