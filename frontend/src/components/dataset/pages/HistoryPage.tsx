"use client";

import { useEffect, useState } from "react";

import BarList from "@/components/charts/BarList";
import SaveRecipe from "@/components/SaveRecipe";
import { useDataset } from "@/components/dataset/DatasetContext";
import { PageBody, Section } from "@/components/ui/PageHeader";
import { getDatasetHistory } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { AppliedStep } from "@/lib/types";
import { ui } from "@/lib/ui";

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
      <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Section title="Versions" description="Each applied step made a new version. Version 1 is the file as uploaded.">
          <ol className="relative flex flex-col gap-0 border-l border-line pl-6">
            {[...dataset.versions].reverse().map((version) => {
              const step = steps?.find((s) => s.to_version === version.number);
              const current = version.number === dataset.current_version;
              return (
                <li key={version.number} className="relative pb-6 last:pb-0">
                  <span
                    className={`absolute top-1 -left-[29px] h-2.5 w-2.5 rounded-full ring-4 ring-surface ${current ? "bg-accent" : "bg-line-strong"}`}
                    aria-hidden
                  />
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <span className="font-medium text-ink">Version {version.number}</span>
                    {current && <span className="rounded bg-accent-soft px-1.5 text-xs text-accent">current</span>}
                    <span className="text-xs text-muted">{formatDateTime(version.created_at)}</span>
                  </div>
                  <p className="mt-1 text-sm text-ink-2">
                    {version.number === 1 ? "Uploaded" : (step?.summary ?? version.created_by)}
                  </p>
                  <p className="tabular mt-0.5 text-xs text-muted">
                    {version.row_count.toLocaleString()} rows × {version.column_count} columns
                    {step && ` · ${step.cells_changed.toLocaleString()} cell(s) changed`}
                    {step && step.rows_before !== step.rows_after && ` · ${step.rows_before - step.rows_after} row(s) removed`}
                    {step?.recommendation_id && (step.source === "ai" ? " · from an AI suggestion" : " · from a suggestion")}
                    {issues.has(version.number) && ` · ${issues.get(version.number)} problem value(s) found`}
                  </p>
                </li>
              );
            })}
          </ol>
          {!!steps?.length && <SaveRecipe datasetId={dataset.id} />}
        </Section>

        <aside className={`${ui.panel} flex flex-col gap-4 p-5`}>
          <h2 className="text-[15px] font-semibold">Problem values per version</h2>
          <BarList items={chart} limit={20} tone="fail" empty="No version has been checked yet." />
          <p className="text-xs text-muted">From the newest report of each version that was checked.</p>
        </aside>
      </div>
    </PageBody>
  );
}
