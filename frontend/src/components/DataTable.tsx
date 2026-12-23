"use client";

import { useEffect, useId, useState } from "react";

import ExportButtons from "@/components/ExportButtons";
import { ApiError, getRows } from "@/lib/api";
import type { DatasetVersion, RowsPage } from "@/lib/types";
import { plural, ui } from "@/lib/ui";

const PAGE = 20;

function stepName(version: DatasetVersion): string {
  return version.number === 1 ? "original upload" : version.created_by.replaceAll("_", " ");
}

/** The rows of one version, with its download. Switch versions to compare the original and the cleaned data. */
export default function DataTable({
  datasetId,
  versions,
  current,
  numericColumns,
}: {
  datasetId: string;
  versions: DatasetVersion[];
  current: number;
  /** Shown right-aligned, so the digits line up. */
  numericColumns: string[];
}) {
  const [version, setVersion] = useState(current);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<RowsPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const selectId = useId();

  // Follow the dataset to its newest version after each applied step.
  const [shownCurrent, setShownCurrent] = useState(current);
  if (shownCurrent !== current) {
    setShownCurrent(current);
    setVersion(current);
    setOffset(0);
  }

  useEffect(() => {
    let cancelled = false;
    getRows(datasetId, { version, offset, limit: PAGE })
      .then(({ data }) => {
        if (!cancelled) {
          setPage(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load the rows.");
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, version, offset]);

  function show(next: number) {
    setVersion(next);
    setOffset(0);
  }

  const total = page?.total_rows ?? 0;
  const loading = page !== null && !error && (page.version !== version || page.offset !== offset);
  const shown = versions.find((v) => v.number === version);
  const cleaned = current > 1;
  const align = (column: string) => (numericColumns.includes(column) ? "text-right" : "text-left");

  return (
    <div className={ui.panel}>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-4 border-b border-line p-4 sm:p-5">
        <div>
          <h2 className="text-lg font-semibold text-ink">
            {version === 1 ? "Original file" : version === current ? "Cleaned data" : `Version ${version}`}
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            {shown && `${plural(shown.row_count, "row")} × ${plural(shown.column_count, "column")} · `}
            {version === 1
              ? "exactly as you uploaded it"
              : version === current
                ? `version ${version}, with every step you approved`
                : `an earlier step: ${shown ? stepName(shown) : ""}`}
          </p>
        </div>
        <ExportButtons datasetId={datasetId} version={version} />
      </div>

      {cleaned && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3 border-b border-line bg-canvas px-4 py-3 sm:px-5">
          <div role="group" aria-label="Data to show" className="inline-flex rounded-md border border-line-strong bg-surface p-0.5">
            {[
              { number: current, label: "Cleaned" },
              { number: 1, label: "Original" },
            ].map(({ number, label }) => (
              <button
                key={label}
                type="button"
                aria-pressed={version === number}
                onClick={() => show(number)}
                className={`rounded px-3 py-1 text-sm font-medium transition-colors ${
                  version === number ? "bg-accent-soft text-accent" : "text-muted hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          {versions.length > 2 && (
            <span className="flex items-center gap-2 text-sm text-muted">
              <label htmlFor={selectId}>or any step:</label>
              <select
                id={selectId}
                value={version}
                onChange={(e) => show(Number(e.target.value))}
                className="rounded-md border border-line-strong bg-surface px-2 py-1 text-sm text-ink"
              >
                {versions.map((v) => (
                  <option key={v.number} value={v.number}>
                    {v.number} · {stepName(v)}
                  </option>
                ))}
              </select>
            </span>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="px-5 py-3 text-sm text-fail">
          {error}
        </p>
      )}
      {!page && !error && <p className="px-5 py-6 text-sm text-muted">Loading the rows…</p>}
      {page && (
        <>
          <div className={`overflow-x-auto transition-opacity ${loading ? "opacity-50" : ""}`} aria-busy={loading}>
            <table className="w-full text-[13px]">
              <thead className="border-b border-line text-muted">
                <tr>
                  <th className="w-14 px-4 py-2.5 text-left font-medium sm:pl-5">Row</th>
                  {page.columns.map((c) => (
                    <th key={c} className={`px-4 py-2.5 font-mono font-medium text-ink ${align(c)}`}>
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line text-ink-2">
                {page.rows.map((row) => (
                  <tr key={String(row._row)} className="hover:bg-canvas">
                    <td className="tabular px-4 py-2 text-faint sm:pl-5">{String(row._row)}</td>
                    {page.columns.map((c) => (
                      <td key={c} className={`px-4 py-2 font-mono whitespace-pre ${align(c)}`}>
                        {row[c] === null ? (
                          <span className="rounded bg-warn-soft px-1.5 py-0.5 font-sans text-xs text-warn">empty</span>
                        ) : (
                          String(row[c])
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 text-sm text-muted sm:px-5">
            <span className="tabular">
              Rows {total ? page.offset + 1 : 0}–{Math.min(page.offset + PAGE, total)} of {total.toLocaleString()}
            </span>
            <span className="flex gap-2">
              <button
                type="button"
                className={`${ui.secondary} ${ui.small}`}
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE))}
              >
                Previous
              </button>
              <button
                type="button"
                className={`${ui.secondary} ${ui.small}`}
                disabled={offset + PAGE >= total}
                onClick={() => setOffset(offset + PAGE)}
              >
                Next
              </button>
            </span>
          </div>
        </>
      )}
    </div>
  );
}
