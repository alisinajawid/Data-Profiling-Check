"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import Sparkline from "@/components/charts/Sparkline";
import PageHeader, { Notice, PageBody } from "@/components/ui/PageHeader";
import Stat from "@/components/ui/Stat";
import { ApiError, listDatasets } from "@/lib/api";
import { onDatasetsChanged } from "@/lib/events";
import { formatShort } from "@/lib/format";
import type { Dataset } from "@/lib/types";
import { plural, ui } from "@/lib/ui";

/** Problem values of the newest report of each version, oldest version first. */
function issueTrend(dataset: Dataset): number[] {
  const byVersion = new Map<number, number>();
  for (const a of [...dataset.analyses].reverse()) byVersion.set(a.version_number, a.quality_issue_count);
  return [...byVersion.entries()].sort((a, b) => a[0] - b[0]).map(([, v]) => v);
}

export default function DatasetsPage() {
  const [items, setItems] = useState<Dataset[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () =>
      listDatasets()
        .then(({ data }) => {
          setItems(data.items);
          setError(null);
        })
        .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load your datasets."));
    void load();
    return onDatasetsChanged(load);
  }, []);

  return (
    <>
      <PageHeader
        title="Datasets"
        description="Open a file to see its problems and clean it. Files are kept for 24 hours; the reports stay."
        actions={
          <Link href="/app/upload" className={ui.primary}>
            Upload a file
          </Link>
        }
      />
      <PageBody wide>
        {error && (
          <Notice tone="fail">
            <span className="flex flex-wrap items-center justify-between gap-3">
              {error}
              <button type="button" className={`${ui.secondary} ${ui.small}`} onClick={() => window.location.reload()}>
                Try again
              </button>
            </span>
          </Notice>
        )}
        {items === null && !error && <p className="text-sm text-muted">Loading…</p>}
        {items?.length === 0 && (
          <div className="mx-auto flex max-w-lg flex-col items-center gap-3 rounded-lg border border-dashed border-line-strong bg-surface px-8 py-14 text-center">
            <h2 className="text-lg font-semibold">No files yet</h2>
            <p className="text-sm text-muted">
              Upload a CSV or Excel file. You will see which cells have problems and get suggested fixes to approve.
            </p>
            <Link href="/app/upload" className={ui.primary}>
              Upload a file
            </Link>
          </div>
        )}
        {items && items.length > 0 && <Summary items={items} />}
        {items && items.length > 0 && (
          <ul className={`${ui.panel} divide-y divide-line`}>
            {items.map((dataset) => (
              <DatasetRow key={dataset.id} dataset={dataset} />
            ))}
          </ul>
        )}
      </PageBody>
    </>
  );
}

/** One file: what it is, what the newest check found, and how long the file is kept. */
function DatasetRow({ dataset }: { dataset: Dataset }) {
  const latest = dataset.analyses[0];
  const version = dataset.versions.find((v) => v.number === dataset.current_version);
  const trend = issueTrend(dataset);
  const active = dataset.status === "active";
  return (
    <li>
      <Link
        href={`/app/datasets/${dataset.id}`}
        className="group grid grid-cols-1 items-center gap-x-6 gap-y-2 px-5 py-4 transition-colors hover:bg-canvas md:grid-cols-[minmax(0,1fr)_5rem_15rem_11rem_1rem]"
      >
        <span className="min-w-0">
          <span className="block truncate font-mono text-sm font-medium text-ink group-hover:text-accent" title={dataset.file_name}>
            {dataset.file_name}
          </span>
          <span className="tabular mt-0.5 block text-sm text-muted">
            {version && `${plural(version.row_count, "row")} × ${plural(version.column_count, "column")}`}
            {dataset.current_version > 1 && ` · ${plural(dataset.current_version - 1, "step")} applied`}
          </span>
        </span>
        <span className="hidden md:block">{trend.length > 1 && <Sparkline values={trend} label={`Failing values by version: ${trend.join(", ")}`} />}</span>
        <span className="flex flex-wrap gap-1.5">
          {!latest && <Pill cls="bg-canvas text-muted">Not checked yet</Pill>}
          {latest &&
            (latest.quality_issue_count ? (
              <Pill cls="bg-fail-soft text-fail">{plural(latest.quality_issue_count, "failing value")}</Pill>
            ) : (
              <Pill cls="bg-pass-soft text-pass">Checks passed</Pill>
            ))}
          {!!latest?.anomaly_flag_count && <Pill cls="bg-warn-soft text-warn">{latest.anomaly_flag_count} unusual</Pill>}
        </span>
        <span className="tabular text-[13px] text-muted">
          <span className="md:block">Uploaded {formatShort(dataset.created_at)}</span>
          <span className="md:hidden"> · </span>
          <span className={`md:block ${active ? "" : "text-warn"}`}>
            {active ? `Kept until ${formatShort(dataset.expires_at)}` : `File ${dataset.status}, report kept`}
          </span>
        </span>
        <span aria-hidden className="hidden text-lg text-faint group-hover:text-accent md:block">
          ›
        </span>
      </Link>
    </li>
  );
}

function Pill({ cls, children }: { cls: string; children: React.ReactNode }) {
  return <span className={`tabular rounded-full px-2.5 py-0.5 text-[13px] font-medium whitespace-nowrap ${cls}`}>{children}</span>;
}

/** Four numbers across all datasets, newest report of each. */
function Summary({ items }: { items: Dataset[] }) {
  const checked = items.filter((d) => d.analyses.length > 0);
  const open = checked.reduce((n, d) => n + d.analyses[0].quality_issue_count, 0);
  const fixed = checked.reduce((n, d) => {
    const trend = issueTrend(d);
    return n + Math.max(0, (trend[0] ?? 0) - (trend.at(-1) ?? 0));
  }, 0);
  return (
    <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat label="Files" value={items.length.toLocaleString()} />
      <Stat label="Checked" value={`${checked.length.toLocaleString()} of ${items.length.toLocaleString()}`} />
      <Stat label="Failing values left" value={open.toLocaleString()} tone={open ? "fail" : "pass"} />
      <Stat label="Fixed by cleaning" value={fixed.toLocaleString()} tone={fixed ? "pass" : "neutral"} />
    </div>
  );
}
