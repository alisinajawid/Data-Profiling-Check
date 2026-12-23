"use client";

import { useEffect, useState } from "react";

import BarList from "@/components/charts/BarList";
import SaveRecipe from "@/components/SaveRecipe";
import { useDataset } from "@/components/dataset/DatasetContext";
import { PageBody, Section } from "@/components/ui/PageHeader";
import { getDatasetHistory } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { AppliedStep } from "@/lib/types";
import { plural, ui } from "@/lib/ui";

export default function HistoryPage() {
  const { dataset } = useDataset();
  const [steps, setSteps] = useState<AppliedStep[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    getDatasetHistory(dataset.id)
      .then(({ data }) => !cancelled && setSteps(data.steps))
      .catch(() => !cancelled && setSteps([]));
    return () => {
      cancelled = true;
    };
  }, [dataset.id, dataset.current_version]);

  // The newest report of each version.
  const issues = new Map<number, number>();
  for (const a of [...dataset.analyses].reverse()) issues.set(a.version_number, a.quality_issue_count);
  const chart = dataset.versions
    .filter((v) => issues.has(v.number))
    .map((v) => ({ label: `version ${v.number}`, value: issues.get(v.number)! }));

  return (
    <PageBody>
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Section title="Every step, newest first" description="Each step you approved made a new version. Nothing is overwritten.">
          <ol className={`${ui.panel} divide-y divide-line`}>
            {[...dataset.versions].reverse().map((version) => {
              const step = steps?.find((s) => s.to_version === version.number);
              const current = version.number === dataset.current_version;
              const left = issues.get(version.number);
              return (
                <li key={version.number} className="flex gap-4 px-5 py-4">
                  <span
                    className={`tabular mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
                      current ? "bg-accent text-white" : "bg-canvas text-muted"
                    }`}
                    title={`Version ${version.number}`}
                  >
                    {version.number}
                  </span>
                  <div className="flex min-w-0 flex-1 flex-col gap-x-4 gap-y-1 sm:flex-row sm:justify-between">
                  <div className="min-w-0">
                    <p className="text-[15px] font-medium break-words text-ink">
                      {version.number === 1 ? "Original file uploaded" : (step?.summary ?? version.created_by.replaceAll("_", " "))}
                    </p>
                    <p className="tabular mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted">
                      {current && <span className="rounded bg-accent-soft px-1.5 text-xs leading-5 font-medium text-accent">current</span>}
                      {[
                        step && step.cells_changed > 0 && `${plural(step.cells_changed, "cell")} changed`,
                        step && step.rows_before !== step.rows_after && `${plural(step.rows_before - step.rows_after, "row")} removed`,
                        `${plural(version.row_count, "row")} × ${plural(version.column_count, "column")}`,
                        step?.recommendation_id && (step.source === "ai" ? "suggested by AI" : "suggested fix"),
                        formatDateTime(version.created_at),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  </div>
                  {left !== undefined && (
                    <span className={`tabular shrink-0 text-sm font-medium ${left ? "text-fail" : "text-pass"}`}>
                      {left ? plural(left, "problem") : "No problems"}
                    </span>
                  )}
                  </div>
                </li>
              );
            })}
          </ol>
        </Section>

        <aside className="flex flex-col gap-6">
          {!!steps?.length && (
            <section className={`${ui.panel} p-5`}>
              <h2 className="text-lg font-semibold">Use these steps again</h2>
              <p className="mt-1 text-sm text-muted">
                Save them as a recipe. Next time you upload a file like this one, replay it from the Clean tab.
              </p>
              <SaveRecipe datasetId={dataset.id} />
            </section>
          )}
          <section className={`${ui.panel} flex flex-col gap-4 p-5`}>
            <h2 className="text-lg font-semibold">Failing values per version</h2>
            <BarList items={chart} limit={20} tone="fail" empty="No version has been checked yet." />
            <p className="text-[13px] text-muted">Only versions that were checked are shown.</p>
          </section>
        </aside>
      </div>
    </PageBody>
  );
}
