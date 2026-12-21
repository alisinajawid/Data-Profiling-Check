"use client";

import { useState } from "react";

import { ApiError, downloadDataset } from "@/lib/api";
import { ui } from "@/lib/ui";

/** Download the current version of the data. */
export default function ExportButtons({ datasetId, version }: { datasetId: string; version: number }) {
  const [error, setError] = useState<string | null>(null);

  async function download(format: "csv" | "xlsx") {
    setError(null);
    try {
      await downloadDataset(datasetId, format);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not download the file.");
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-sm text-ink-2">Download version {version}:</span>
      {(["csv", "xlsx"] as const).map((format) => (
        <button key={format} type="button" className={`${ui.secondary} ${ui.small}`} onClick={() => void download(format)}>
          {format.toUpperCase()}
        </button>
      ))}
      {error && <span className="text-xs text-fail">{error}</span>}
    </div>
  );
}
