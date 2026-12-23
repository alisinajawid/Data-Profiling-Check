import type { CheckResult } from "@/lib/types";
import { DIMENSIONS } from "@/components/charts/CheckBars";
import StatusBadge from "@/components/ui/StatusBadge";
import { plainFormat, plural, ui } from "@/lib/ui";

function Evidence({ check }: { check: CheckResult }) {
  if (check.evidence.length === 0) return null;
  return (
    <div className="overflow-x-auto border-t border-line">
      {/* Fixed widths, so the columns line up from one check to the next. */}
      <table className="w-full min-w-[520px] table-fixed text-left text-sm">
        <thead className="text-[13px] text-muted">
          <tr>
            <th className="w-20 py-2 pl-5 font-medium">Row</th>
            <th className="w-32 py-2 pr-4 font-medium">Record</th>
            <th className="w-44 py-2 pr-4 font-medium">Value</th>
            <th className="py-2 pr-5 font-medium">Why it failed</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line border-t border-line text-ink-2">
          {check.evidence.map((item, index) => (
            <tr key={`${item.row_number}-${index}`} className="align-top">
              <td className="tabular py-2.5 pl-5 font-medium text-ink">{item.row_number}</td>
              <td className="py-2.5 pr-4 font-mono text-[13px] break-words">{item.record_id ?? "—"}</td>
              <td className="py-2.5 pr-4 font-mono text-[13px] break-words">
                {item.value === null ? (
                  <span className="rounded bg-warn-soft px-1.5 py-0.5 font-sans text-xs text-warn">empty</span>
                ) : (
                  <span className="text-fail">{String(item.value)}</span>
                )}
              </td>
              <td className="py-2.5 pr-5 first-letter:uppercase">{plainFormat(item.reason)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {check.evidence_truncated && (
        <p className="border-t border-line px-5 py-2.5 text-[13px] text-muted">
          Showing the first {check.evidence.length} of {check.failed_count.toLocaleString()}.
        </p>
      )}
    </div>
  );
}

function FailedCheck({ check }: { check: CheckResult }) {
  return (
    <li className={`${ui.panel} overflow-hidden`}>
      <div className="flex flex-col gap-1 px-5 py-4">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <StatusBadge status="failed" />
          <h3 className="text-[15px] font-medium break-words text-ink">{plainFormat(check.rule)}</h3>
          <span className="tabular text-sm text-muted sm:ml-auto">
            {check.failed_count.toLocaleString()} of {plural(check.evaluated_count, "value")}
          </span>
        </div>
        {check.message && <p className="text-sm text-muted">{check.message}</p>}
      </div>
      <Evidence check={check} />
    </li>
  );
}

/** Quality findings by dimension: failed checks with their evidence first, the others folded away at the end. */
export default function QualityChecks({ checks }: { checks: CheckResult[] }) {
  const rest = checks.filter((c) => c.status !== "failed");
  return (
    <div className="flex flex-col gap-9">
      {DIMENSIONS.map(({ key, label, meaning }) => {
        const failed = checks.filter((c) => c.dimension === key && c.status === "failed");
        if (failed.length === 0) return null;
        return (
          <section key={key} id={key} className="flex scroll-mt-6 flex-col gap-3">
            <div>
              <h2 className="text-lg font-semibold text-ink">{label}</h2>
              <p className="text-sm text-muted">{meaning}</p>
            </div>
            <ul className="flex flex-col gap-3">
              {failed.map((check, index) => (
                <FailedCheck key={`${check.check_id}-${check.column}-${index}`} check={check} />
              ))}
            </ul>
          </section>
        );
      })}
      {rest.length > 0 && (
        <details className={ui.panel} open={rest.length === checks.length}>
          <summary className="cursor-pointer px-5 py-4 text-[15px] font-medium text-ink">
            Passed and skipped checks ({rest.length})
          </summary>
          <ul className="divide-y divide-line border-t border-line">
            {rest.map((check, index) => (
              <li key={`${check.check_id}-${check.column}-${index}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3 text-sm">
                <StatusBadge status={check.status} />
                <span className="text-ink-2">{plainFormat(check.rule)}</span>
                <span className="tabular text-[13px] text-muted sm:ml-auto">
                  {check.status === "skipped" ? (check.message ?? "not run") : `${plural(check.evaluated_count, "value")} checked`}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
