"use client";

import { useEffect, useId, useState } from "react";

import { ApiError, getRows } from "@/lib/api";
import type { DatasetVersion, RowsPage } from "@/lib/types";

const PAGE = 20;

/** Browse the rows of any stored version, so the original and the cleaned data can be compared. */
export default function DataTable({
  datasetId,
  versions,
  current,
}: {
  datasetId: string;
  versions: DatasetVersion[];
  current: number;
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

  const total = page?.total_rows ?? 0;
  const button =
    "rounded border border-line-strong px-2 py-0.5 disabled:opacity-40";

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-2">
        <span className="flex items-center gap-1">
          <label htmlFor={selectId}>Version</label>
          <select
            id={selectId}
            value={version}
            onChange={(e) => {
              setVersion(Number(e.target.value));
              setOffset(0);
            }}
            className="rounded border border-line-strong bg-surface px-1 py-0.5"
          >
            {versions.map((v) => (
              <option key={v.number} value={v.number}>
                {v.number} · {v.number === 1 ? "original upload" : v.created_by.replaceAll("_", " ")}
              </option>
            ))}
          </select>
        </span>
        {page && (
          <span>
            rows {total ? offset + 1 : 0}–{Math.min(offset + PAGE, total)} of {total.toLocaleString()}
          </span>
        )}
        <button type="button" className={button} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
          Previous
        </button>
        <button type="button" className={button} disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
          Next
        </button>
      </div>
      {error && <p className="text-xs text-fail">{error}</p>}
      {page && (
        <div className="max-h-96 overflow-auto rounded border border-line">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-canvas text-muted">
              <tr>
                <th className="px-2 py-1 font-medium">Row</th>
                {page.columns.map((c) => (
                  <th key={c} className="px-2 py-1 font-mono font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink-2">
              {page.rows.map((row) => (
                <tr key={String(row._row)}>
                  <td className="px-2 py-1 tabular-nums text-muted">{String(row._row)}</td>
                  {page.columns.map((c) => (
                    <td key={c} className="whitespace-pre px-2 py-1 font-mono">
                      {row[c] === null ? <span className="text-faint">—</span> : String(row[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
