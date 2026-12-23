"use client";

import { useState } from "react";

import { ApiError, downloadDataset } from "@/lib/api";
import { ui } from "@/lib/ui";

const FORMATS = [
  { format: "xlsx", label: "Download Excel", style: ui.primary },
  { format: "csv", label: "Download CSV", style: ui.secondary },
] as const;

/** Download the version that is on screen. */
export default function ExportButtons({ datasetId, version }: { datasetId: string; version: number }) {
  const [busy, setBusy] = useState<"csv" | "xlsx" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function download(format: "csv" | "xlsx") {
    setError(null);
    setBusy(format);
    try {
      await downloadDataset(datasetId, format, version);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not download the file.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      {FORMATS.map(({ format, label, style }) => (
        <button key={format} type="button" className={style} disabled={busy !== null} onClick={() => void download(format)}>
          {busy === format ? "Preparing…" : label}
        </button>
      ))}
      {error && (
        <span role="alert" className="text-xs text-fail">
          {error}
        </span>
      )}
    </div>
  );
}
