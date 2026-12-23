"use client";

import Link from "next/link";
import { useState } from "react";

import CheckBars from "@/components/charts/CheckBars";
import { useDataset } from "@/components/dataset/DatasetContext";
import QualityChecks from "@/components/QualityChecks";
import RulesEditor, { parseRules } from "@/components/RulesEditor";
import SuggestRules from "@/components/SuggestRules";
import { Notice, PageBody } from "@/components/ui/PageHeader";
import { ApiError, analyzeDataset } from "@/lib/api";
import { notifyDatasetsChanged } from "@/lib/events";
import { plural, ui } from "@/lib/ui";

export default function QualityPage() {
  const { dataset, report, reload } = useDataset();
  const [rules, setRules] = useState(() => (report ? JSON.stringify(report.config, null, 2) : ""));
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function rerun() {
    const { config, error: problem } = parseRules(rules);
    if (problem) return setError(problem);
    setRunning(true);
    setError(null);
    try {
      await analyzeDataset(dataset.id, config);
      notifyDatasetsChanged();
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not run the checks.");
    } finally {
      setRunning(false);
    }
  }

  const checks = report?.quality_checks ?? [];
  const failed = checks.filter((c) => c.status === "failed").length;
  const evaluated = checks.filter((c) => c.status !== "skipped").length;

  return (
    <PageBody>
      <div className="flex flex-col gap-8">
        {report ? (
          <section className={`${ui.panel} flex flex-col gap-5 p-5 sm:p-6`}>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className={`text-xl font-semibold tracking-tight ${failed ? "text-ink" : "text-pass"}`}>
                  {failed ? `${failed} of ${plural(evaluated, "check")} failed` : "Every check passed"}
                </h2>
                <p className="mt-1 text-[15px] text-ink-2">
                  {failed ? "Below is each failed check, with the exact rows and the reason." : "No value breaks a rule."}
                </p>
              </div>
              {failed > 0 && dataset.status === "active" && (
                <Link href={`/app/datasets/${dataset.id}/clean`} className={`${ui.primary} px-4 py-2.5`}>
                  Fix these problems
                </Link>
              )}
            </div>
            <CheckBars checks={checks} />
          </section>
        ) : (
          <p className="text-sm text-muted">The checks have not run yet. Run them from the Overview.</p>
        )}
        {dataset.status === "active" && (
          <details className={ui.panel}>
            <summary className="cursor-pointer px-5 py-4 text-[15px] font-medium text-ink">
              Change the rules and check again
              <span className="mt-0.5 block text-sm font-normal text-muted sm:ml-4 sm:mt-0 sm:inline">
                required columns, ranges, date formats, totals
              </span>
            </summary>
            <div className="flex flex-col gap-4 border-t border-line p-5">
              <SuggestRules datasetId={dataset.id} disabled={running} onRules={(config) => setRules(JSON.stringify(config, null, 2))} />
              <RulesEditor value={rules} onChange={setRules} disabled={running} />
              {error && <Notice tone="fail">{error}</Notice>}
              <button type="button" className={`${ui.primary} self-start`} disabled={running} onClick={() => void rerun()}>
                {running ? "Checking…" : `Check version ${dataset.current_version} with these rules`}
              </button>
            </div>
          </details>
        )}
        {report && <QualityChecks checks={checks} />}
      </div>
    </PageBody>
  );
}
