"use client";

import { useState } from "react";

import type { CheckResult } from "@/lib/types";
import { DIMENSIONS } from "@/components/charts/CheckBars";
import StatusBadge from "@/components/ui/StatusBadge";
import { ui } from "@/lib/ui";

function Evidence({ check }: { check: CheckResult }) {
  if (check.evidence.length === 0) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[13px]">
        <thead className="text-xs text-muted">
          <tr className="border-b border-line">
            <th className="py-1.5 pr-4 font-medium">Row</th>
            <th className="py-1.5 pr-4 font-medium">Record</th>
            <th className="py-1.5 pr-4 font-medium">Value</th>
            <th className="py-1.5 font-medium">Why it failed</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line text-ink-2">
          {check.evidence.map((item, index) => (
            <tr key={`${item.row_number}-${index}`} className="align-top">
              <td className="tabular py-1.5 pr-4">{item.row_number}</td>
              <td className="py-1.5 pr-4 font-mono text-xs">{item.record_id ?? "—"}</td>
              <td className="py-1.5 pr-4 font-mono text-xs">
                {item.value === null ? <span className="text-faint">(empty)</span> : String(item.value)}
              </td>
              <td className="py-1.5">{item.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {check.evidence_truncated && (
        <p className="mt-2 text-xs text-muted">
          Showing the first {check.evidence.length} of {check.failed_count.toLocaleString()}.
        </p>
      )}
    </div>
  );
}

function FailedCheck({ check }: { check: CheckResult }) {
  return (
    <li className={`${ui.panel} flex flex-col gap-3 p-4`}>
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status="failed" />
        <span className="font-medium text-ink">{check.rule}</span>
        <span className="tabular ml-auto text-xs text-muted">
          {check.failed_count.toLocaleString()} of {check.evaluated_count.toLocaleString()} values
        </span>
      </div>
      {check.message && <p className="text-sm text-muted">{check.message}</p>}
      <Evidence check={check} />
    </li>
  );
}

/** Quality findings by dimension: failed checks open with their evidence, passed ones folded away. */
export default function QualityChecks({ checks }: { checks: CheckResult[] }) {
  const [showPassed, setShowPassed] = useState(false);
  const failedTotal = checks.filter((c) => c.status === "failed").length;

  return (
    <div className="flex flex-col gap-8">
      {failedTotal === 0 && (
        <p className="rounded-md border border-pass/25 bg-pass-soft px-3.5 py-2.5 text-sm text-pass">
          Every check passed.
        </p>
      )}
      {DIMENSIONS.map(({ key, label, meaning }) => {
        const group = checks.filter((check) => check.dimension === key);
        if (group.length === 0) return null;
        const failed = group.filter((c) => c.status === "failed");
        const rest = group.filter((c) => c.status !== "failed");
        return (
          <section key={key} className="flex flex-col gap-3">
            <div className="flex flex-wrap items-baseline gap-x-3">
              <h2 className="text-[15px] font-semibold text-ink">{label}</h2>
              <span className="text-sm text-muted">{meaning}</span>
              <span className={`tabular ml-auto text-sm ${failed.length ? "text-fail" : "text-pass"}`}>
                {failed.length ? `${failed.length} of ${group.length} failed` : `all ${group.length} passed`}
              </span>
            </div>
            {failed.length > 0 && (
              <ul className="flex flex-col gap-3">
                {failed.map((check, index) => (
                  <FailedCheck key={`${check.check_id}-${check.column}-${index}`} check={check} />
                ))}
              </ul>
            )}
            {rest.length > 0 && showPassed && (
              <ul className={`${ui.panel} divide-y divide-line`}>
                {rest.map((check, index) => (
                  <li key={`${check.check_id}-${check.column}-${index}`} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
                    <StatusBadge status={check.status} />
                    <span className="text-ink-2">{check.rule}</span>
                    <span className="tabular ml-auto text-xs text-muted">
                      {check.status === "skipped"
                        ? check.message ?? "not run"
                        : `${check.evaluated_count.toLocaleString()} values checked`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
      <button type="button" className={`${ui.secondary} self-start`} onClick={() => setShowPassed((v) => !v)}>
        {showPassed ? "Hide the passed checks" : `Show the passed and skipped checks (${checks.length - failedTotal})`}
      </button>
    </div>
  );
}
