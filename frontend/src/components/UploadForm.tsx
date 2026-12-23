"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { ALLOWED_EXTENSIONS, ApiError, MAX_UPLOAD_MB, analyzeDataset, uploadDataset } from "@/lib/api";
import { notifyDatasetsChanged } from "@/lib/events";
import { formatBytes } from "@/lib/format";
import { ui } from "@/lib/ui";

import RulesEditor, { parseRules } from "./RulesEditor";

type State =
  | { kind: "idle" }
  | { kind: "working"; step: "upload" | "analyse" }
  | { kind: "error"; message: string; code?: string; requestId?: string | null };

/** Quick checks in the browser, so obvious mistakes fail without an upload. */
function checkFile(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext))) return `Choose a ${ALLOWED_EXTENSIONS.join(" or ")} file.`;
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) return `The file is ${formatBytes(file.size)}. The maximum is ${MAX_UPLOAD_MB} MB.`;
  return null;
}

/** Upload a file, run the checks, then open the dataset. */
export default function UploadForm() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [state, setState] = useState<State>({ kind: "idle" });
  const [rules, setRules] = useState("");
  const [useForest, setUseForest] = useState(false);
  const busy = state.kind === "working";

  function choose(next: File | null) {
    setFile(next);
    const problem = next && checkFile(next);
    setState(problem ? { kind: "error", message: problem } : { kind: "idle" });
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || checkFile(file)) return;
    const { config, error: rulesError } = parseRules(rules);
    if (rulesError) return setState({ kind: "error", message: rulesError });
    const finalConfig = useForest ? { ...config, anomaly: { ...config?.anomaly, use_isolation_forest: true } } : config;

    setState({ kind: "working", step: "upload" });
    try {
      const { data: dataset } = await uploadDataset(file, { sheetName: finalConfig?.sheet_name ?? undefined });
      notifyDatasetsChanged();
      setState({ kind: "working", step: "analyse" });
      await analyzeDataset(dataset.id, finalConfig);
      notifyDatasetsChanged();
      router.push(`/app/datasets/${dataset.id}`);
    } catch (error) {
      setState(
        error instanceof ApiError
          ? { kind: "error", message: error.message, code: error.code, requestId: error.requestId }
          : { kind: "error", message: "Something went wrong. Try again." },
      );
    }
  }

  return (
    <form onSubmit={submit} className="flex max-w-2xl flex-col gap-5">
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (!busy) choose(e.dataTransfer.files[0] ?? null);
        }}
        className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed px-6 py-14 text-center transition-colors ${
          dragging ? "border-accent bg-accent-soft" : file ? "border-accent/50 bg-surface" : "border-line-strong bg-surface hover:border-accent hover:bg-accent-soft/40"
        } ${busy ? "pointer-events-none opacity-60" : ""}`}
      >
        <input
          ref={inputRef}
          type="file"
          accept={ALLOWED_EXTENSIONS.join(",")}
          disabled={busy}
          onChange={(e) => choose(e.target.files?.[0] ?? null)}
          className="sr-only"
        />
        <span aria-hidden className="mb-1 flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-accent">
          <svg width="22" height="22" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round">
            <path d={file ? "M3 8.5 6.5 12 13 4.5" : "M8 10.5V2.5M4.5 6 8 2.5 11.5 6M2.5 10.5v2a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1v-2"} />
          </svg>
        </span>
        {file ? (
          <>
            <span className="font-mono text-[15px] font-medium text-ink">{file.name}</span>
            <span className="text-sm text-muted">{formatBytes(file.size)} · click to choose another file</span>
          </>
        ) : (
          <>
            <span className="text-lg font-semibold text-ink">Drop a file here, or click to choose one</span>
            <span className="text-sm text-muted">
              .csv or .xlsx, up to {MAX_UPLOAD_MB} MB
            </span>
          </>
        )}
      </label>

      <details className="rounded-lg border border-line bg-surface">
        <summary className="cursor-pointer px-5 py-4 text-[15px] font-medium text-ink">
          Your own rules <span className="font-normal text-muted">(optional)</span>
        </summary>
        <div className="flex flex-col gap-4 border-t border-line p-5">
          <RulesEditor value={rules} onChange={setRules} disabled={busy} />
          <label className="flex items-start gap-2.5 text-sm text-ink">
            <input type="checkbox" className="mt-1" checked={useForest} disabled={busy} onChange={(e) => setUseForest(e.target.checked)} />
            <span>
              Also look for unusual combinations of values (Isolation Forest)
              <span className="block text-xs text-muted">Unusual single values are always checked.</span>
            </span>
          </label>
        </div>
      </details>

      <div aria-live="polite" className="flex flex-col gap-3">
        {state.kind === "error" && (
          <div className="rounded-md border border-fail/25 bg-fail-soft px-3.5 py-2.5 text-sm text-fail">
            <p className="font-medium">{state.message}</p>
            {(state.code || state.requestId) && (
              <p className="mt-1 font-mono text-xs opacity-80">
                {state.code}
                {state.requestId && ` · request ${state.requestId}`}
              </p>
            )}
          </div>
        )}
        <div className="flex items-center gap-3">
          <button type="submit" className={`${ui.primary} px-5 py-2.5 text-[15px]`} disabled={!file || busy || (file !== null && checkFile(file) !== null)}>
            {busy ? (state.step === "upload" ? "Uploading…" : "Checking the data…") : "Upload and check"}
          </button>
          {busy && <span className="text-sm text-muted">This takes a few seconds for most files.</span>}
        </div>
      </div>
    </form>
  );
}
