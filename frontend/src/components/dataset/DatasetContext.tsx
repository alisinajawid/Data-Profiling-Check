"use client";

import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { ApiError, analyzeDataset, getAnalysis, getDataset } from "@/lib/api";
import { notifyDatasetsChanged } from "@/lib/events";
import type { AnalysisReport, Dataset } from "@/lib/types";
import { ui } from "@/lib/ui";

interface DatasetState {
  dataset: Dataset;
  /** The newest saved report (any version), or null when the checks never ran. */
  report: AnalysisReport | null;
  /** Load the dataset and its newest report again (after a cleaning step, say). */
  reload: () => Promise<void>;
  /** Run the checks on the current version with the rules of the newest report. */
  runChecks: () => Promise<void>;
  checking: boolean;
}

const Context = createContext<DatasetState | null>(null);

export function useDataset(): DatasetState {
  const value = useContext(Context);
  if (!value) throw new Error("useDataset must be used inside DatasetProvider");
  return value;
}

export function DatasetProvider({ id, children }: { id: string; children: React.ReactNode }) {
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [report, setReport] = useState<AnalysisReport | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [checking, setChecking] = useState(false);

  const reload = useCallback(async () => {
    try {
      const { data } = await getDataset(id);
      const latest = data.analyses[0];
      const nextReport = latest ? (await getAnalysis(latest.id)).data : null;
      setDataset(data);
      setReport(nextReport);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError("Could not load this dataset.", "unknown"));
    }
  }, [id]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- load on open
    void reload();
  }, [reload]);

  const runChecks = useCallback(async () => {
    setChecking(true);
    try {
      await analyzeDataset(id, report?.config);
      await reload();
      notifyDatasetsChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError("Could not run the checks.", "unknown"));
    } finally {
      setChecking(false);
    }
  }, [id, report, reload]);

  if (error && !dataset) {
    const missing = error.status === 404;
    return (
      <div className="px-6 py-10 lg:px-10">
        <h1 className="text-lg font-semibold text-ink">{missing ? "This dataset does not exist" : "Could not open this dataset"}</h1>
        <p className="mt-1 text-sm text-muted">
          {missing ? "It may have been deleted, or it belongs to another account." : error.message}
        </p>
        <div className="mt-4 flex gap-2">
          {!missing && (
            <button type="button" className={ui.primary} onClick={() => void reload()}>
              Try again
            </button>
          )}
          <Link href="/app" className={ui.secondary}>
            Back to datasets
          </Link>
        </div>
      </div>
    );
  }
  if (!dataset) return <p className="px-6 py-10 text-sm text-muted lg:px-10">Loading the dataset…</p>;

  return <Context.Provider value={{ dataset, report, reload, runChecks, checking }}>{children}</Context.Provider>;
}
