"use client";

import { useRef, useState } from "react";

import {
  ALLOWED_EXTENSIONS,
  ApiError,
  MAX_UPLOAD_MB,
  createAnalysis,
} from "@/lib/api";
import type { AnalysisReport } from "@/lib/types";

import ProfileTable from "./ProfileTable";
import QualityChecks from "./QualityChecks";
import RulesEditor, { parseRules } from "./RulesEditor";

type State =
  | { kind: "idle" }
  | { kind: "uploading"; fileName: string }
  | { kind: "done"; report: AnalysisReport; requestId: string | null }
  | { kind: "error"; message: string; code?: string; requestId?: string | null };

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Quick checks in the browser, so obvious mistakes fail without an upload. */
function checkFile(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return `Please choose a ${ALLOWED_EXTENSIONS.join(" or ")} file.`;
  }
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    return `The file is ${formatBytes(file.size)}. The maximum is ${MAX_UPLOAD_MB} MB.`;
  }
  return null;
}

export default function UploadForm() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [state, setState] = useState<State>({ kind: "idle" });
  const [rules, setRules] = useState("");

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;

    const problem = checkFile(file);
    if (problem) {
      setState({ kind: "error", message: problem, code: "checked_in_browser" });
      return;
    }

    const { config, error: rulesError } = parseRules(rules);
    if (rulesError) {
      setState({ kind: "error", message: rulesError, code: "checked_in_browser" });
      return;
    }

    setState({ kind: "uploading", fileName: file.name });
    try {
      const { data, requestId } = await createAnalysis(file, config);
      setState({ kind: "done", report: data, requestId });
    } catch (error) {
      if (error instanceof ApiError) {
        setState({
          kind: "error",
          message: error.message,
          code: error.code,
          requestId: error.requestId,
        });
      } else {
        setState({ kind: "error", message: "Unexpected error. Please try again." });
      }
    }
  }

  function reset() {
    setFile(null);
    setState({ kind: "idle" });
    if (inputRef.current) inputRef.current.value = "";
  }

  const busy = state.kind === "uploading";

  return (
    <section className="flex flex-col gap-4 rounded-lg border border-zinc-200 p-5 dark:border-zinc-800">
      <h2 className="font-medium text-zinc-900 dark:text-zinc-50">Upload a file</h2>

      <form onSubmit={handleSubmit} className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <input
          ref={inputRef}
          type="file"
          accept={ALLOWED_EXTENSIONS.join(",")}
          disabled={busy}
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null);
            setState({ kind: "idle" });
          }}
          className="flex-1 text-sm text-zinc-700 file:mr-3 file:rounded-md file:border-0 file:bg-zinc-100 file:px-3 file:py-1.5 file:text-sm file:font-medium hover:file:bg-zinc-200 dark:text-zinc-300 dark:file:bg-zinc-800 dark:file:text-zinc-200"
        />
        <button
          type="submit"
          disabled={!file || busy}
          className="rounded-md bg-zinc-900 px-4 py-1.5 text-sm font-medium text-white hover:bg-zinc-700 disabled:opacity-40 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
        >
          {busy ? "Analysing…" : "Analyse"}
        </button>
      </form>

      <RulesEditor value={rules} onChange={setRules} disabled={busy} />

      <p className="text-xs text-zinc-500">
        CSV or Excel (.xlsx), up to {MAX_UPLOAD_MB} MB. The file is deleted from the
        server right after the analysis; only the results are kept.
      </p>

      <div aria-live="polite" className="text-sm">
        {state.kind === "uploading" && (
          <p className="text-zinc-600 dark:text-zinc-400">Uploading {state.fileName} …</p>
        )}

        {state.kind === "error" && (
          <div className="rounded-md border border-red-200 bg-red-50 p-3 dark:border-red-900 dark:bg-red-950">
            <p className="font-medium text-red-700 dark:text-red-300">{state.message}</p>
            {(state.code || state.requestId) && (
              <p className="mt-1 font-mono text-xs text-red-600/80 dark:text-red-400/80">
                {state.code}
                {state.requestId && ` · request ${state.requestId}`}
              </p>
            )}
          </div>
        )}

        {state.kind === "done" && (
          <div className="flex flex-col gap-3 rounded-md border border-emerald-200 bg-emerald-50 p-3 dark:border-emerald-900 dark:bg-emerald-950">
            <p className="font-medium text-emerald-800 dark:text-emerald-300">
              {state.report.dataset.file_name} was read successfully.
            </p>
            <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-zinc-700 dark:text-zinc-300">
              <dt>Format</dt>
              <dd>
                {state.report.dataset.file_format.toUpperCase()}
                {state.report.dataset.sheet_name && ` (sheet “${state.report.dataset.sheet_name}”)`}
              </dd>
              <dt>Size</dt>
              <dd>{formatBytes(state.report.dataset.size_bytes)}</dd>
              <dt>Rows</dt>
              <dd>{state.report.dataset.row_count.toLocaleString()}</dd>
              <dt>Columns</dt>
              <dd>{state.report.dataset.column_count}</dd>
              <dt>Processing</dt>
              <dd>{state.report.processing_time_ms} ms</dd>
              {state.requestId && (
                <>
                  <dt>Request ID</dt>
                  <dd className="font-mono text-xs leading-5">{state.requestId}</dd>
                </>
              )}
            </dl>
            <ProfileTable profile={state.report.profile} />
            <QualityChecks
              checks={state.report.quality_checks}
              summary={state.report.summary}
            />
            <p className="text-xs text-zinc-500">
              Anomaly detection is added in the next phase.
            </p>
          </div>
        )}
      </div>

      {(state.kind === "done" || state.kind === "error") && (
        <button
          type="button"
          onClick={reset}
          className="self-start text-sm text-zinc-600 underline underline-offset-2 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
        >
          Upload another file
        </button>
      )}
    </section>
  );
}
