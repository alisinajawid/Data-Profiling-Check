"use client";

import { useState } from "react";

import { useDataset } from "@/components/dataset/DatasetContext";
import QualityChecks from "@/components/QualityChecks";
import RulesEditor, { parseRules } from "@/components/RulesEditor";
import SuggestRules from "@/components/SuggestRules";
import { Notice, PageBody } from "@/components/ui/PageHeader";
import { ApiError, analyzeDataset } from "@/lib/api";
import { notifyDatasetsChanged } from "@/lib/events";
import { ui } from "@/lib/ui";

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

  return (
    <PageBody>
      <div className="flex flex-col gap-8">
        {dataset.status === "active" && (
          <details className="rounded-lg border border-line bg-surface">
            <summary className="cursor-pointer px-4 py-3 text-sm font-medium text-ink">Change the rules and check again</summary>
            <div className="flex flex-col gap-3 border-t border-line p-4">
              <SuggestRules datasetId={dataset.id} disabled={running} onRules={(config) => setRules(JSON.stringify(config, null, 2))} />
              <RulesEditor value={rules} onChange={setRules} disabled={running} />
              {error && <Notice tone="fail">{error}</Notice>}
              <button type="button" className={`${ui.primary} self-start`} disabled={running} onClick={() => void rerun()}>
                {running ? "Checking…" : `Check version ${dataset.current_version} with these rules`}
              </button>
            </div>
          </details>
        )}
        {report ? (
          <QualityChecks checks={report.quality_checks} />
        ) : (
          <p className="text-sm text-muted">The checks have not run yet. Run them from the Overview.</p>
        )}
      </div>
    </PageBody>
  );
}
