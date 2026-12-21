"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import Sparkline from "@/components/charts/Sparkline";
import PageHeader, { Notice, PageBody } from "@/components/ui/PageHeader";
import { ApiError, listDatasets } from "@/lib/api";
import { onDatasetsChanged } from "@/lib/events";
import { formatShort } from "@/lib/format";
import type { Dataset } from "@/lib/types";
import { ui } from "@/lib/ui";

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
        description="Every file you upload, with its newest check. Working copies are kept for 24 hours; reports stay."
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
          <div className="flex max-w-lg flex-col items-start gap-3 rounded-lg border border-dashed border-line-strong p-8">
            <h2 className="text-[15px] font-semibold">No datasets yet</h2>
            <p className="text-sm text-muted">
              Upload a CSV or Excel file. You will see which cells have problems and get suggested fixes to approve.
            </p>
            <Link href="/app/upload" className={ui.primary}>
              Upload a file
            </Link>
          </div>
        )}
        {items && items.length > 0 && (
          <ul className={`${ui.panel} divide-y divide-line md:hidden`}>
            {items.map((dataset) => {
              const latest = dataset.analyses[0];
              const version = dataset.versions.find((v) => v.number === dataset.current_version);
              return (
                <li key={dataset.id}>
                  <Link href={`/app/datasets/${dataset.id}`} className="flex flex-col gap-1 px-4 py-3 active:bg-canvas">
                    <span className="truncate font-mono text-[13px] font-medium text-ink">{dataset.file_name}</span>
                    <span className="tabular text-xs text-muted">
                      {version && `${version.row_count.toLocaleString()} × ${version.column_count} · `}version {dataset.current_version}
                      {dataset.status !== "active" && ` · ${dataset.status}`}
                    </span>
                    {latest ? (
                      <span className="text-xs">
                        <span className={latest.quality_issue_count ? "text-fail" : "text-pass"}>
                          {latest.quality_issue_count} problem value(s)
                        </span>
                        <span className={latest.anomaly_flag_count ? "text-warn" : "text-muted"}> · {latest.anomaly_flag_count} unusual</span>
                      </span>
                    ) : (
                      <span className="text-xs text-muted">not checked</span>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
        {items && items.length > 0 && (
          <div className={`${ui.panel} hidden overflow-x-auto md:block`}>
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="border-b border-line text-xs whitespace-nowrap text-muted">
                <tr>
                  <th className="px-4 py-2.5 font-medium">File</th>
                  <th className="px-4 py-2.5 text-right font-medium">Rows × columns</th>
                  <th className="px-4 py-2.5 text-right font-medium">Version</th>
                  <th className="px-4 py-2.5 font-medium">Problem values</th>
                  <th className="px-4 py-2.5 text-right font-medium">Unusual</th>
                  <th className="px-4 py-2.5 font-medium">Working copy</th>
                  <th className="px-4 py-2.5 font-medium">Uploaded</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {items.map((dataset) => {
                  const latest = dataset.analyses[0];
                  const version = dataset.versions.find((v) => v.number === dataset.current_version);
                  const trend = issueTrend(dataset);
                  const href = `/app/datasets/${dataset.id}`;
                  return (
                    <tr key={dataset.id} className="group hover:bg-canvas">
                      <td className="px-4 py-3">
                        <Link href={href} title={dataset.file_name} className="block max-w-[20rem] truncate font-mono text-[13px] font-medium text-ink group-hover:text-accent">
                          {dataset.file_name}
                        </Link>
                      </td>
                      <td className="tabular px-4 py-3 text-right whitespace-nowrap text-ink-2">
                        {version ? `${version.row_count.toLocaleString()} × ${version.column_count}` : "—"}
                      </td>
                      <td className="tabular px-4 py-3 text-right text-ink-2">{dataset.current_version}</td>
                      <td className="px-4 py-3">
                        {latest ? (
                          <span className="flex items-center gap-3">
                            <span className={`tabular w-8 font-medium ${latest.quality_issue_count ? "text-fail" : "text-pass"}`}>
                              {latest.quality_issue_count}
                            </span>
                            <Sparkline values={trend} label={`Problem values by version: ${trend.join(", ")}`} />
                          </span>
                        ) : (
                          <span className="text-muted">not checked</span>
                        )}
                      </td>
                      <td className={`tabular px-4 py-3 text-right ${latest?.anomaly_flag_count ? "text-warn" : "text-ink-2"}`}>
                        {latest ? latest.anomaly_flag_count : "—"}
                      </td>
                      <td className="px-4 py-3 text-ink-2">
                        {dataset.status === "active" ? (
                          <span className="text-xs whitespace-nowrap">until {formatShort(dataset.expires_at)}</span>
                        ) : (
                          <span className="text-xs text-muted">{dataset.status}</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs whitespace-nowrap text-muted">{formatShort(dataset.created_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </PageBody>
    </>
  );
}
