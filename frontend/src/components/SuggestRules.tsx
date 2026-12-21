"use client";

import { useState } from "react";

import { ApiError, suggestRules } from "@/lib/api";
import type { AnalysisConfig, RulesResult } from "@/lib/types";
import { ui } from "@/lib/ui";

/** Ask the AI for rules; they fill the box below and run only when the person checks again. */
export default function SuggestRules({
  datasetId,
  disabled,
  onRules,
}: {
  datasetId: string;
  disabled?: boolean;
  onRules: (config: AnalysisConfig) => void;
}) {
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<RulesResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setLoading(true);
    setError(null);
    try {
      const { data } = await suggestRules(datasetId);
      setResult(data);
      if (data.config) onRules(data.config);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not suggest rules.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 rounded-md bg-canvas p-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className={`${ui.secondary} ${ui.small}`} disabled={disabled || loading} onClick={() => void run()}>
          {loading ? "Thinking…" : "Suggest rules with AI"}
        </button>
        <span className={ui.hint}>The AI sees a masked summary, never the file. Suggested rules replace the box below; review them before checking.</span>
      </div>
      {error && <p className="text-fail">{error}</p>}
      {result && (
        <div className="flex flex-col gap-1">
          {result.message && <p className="text-ink-2">{result.message}</p>}
          {result.reasons.map((r) => (
            <p key={r.rule} className="text-ink-2">
              <span className="font-medium text-ink">{r.rule}</span>: {r.why}
            </p>
          ))}
          {result.dropped.length > 0 && (
            <p className="text-xs text-muted">
              Left out: {result.dropped.map((d) => `${d.rule} (${d.reason})`).join("; ")}
            </p>
          )}
          {result.model && <p className="text-xs text-muted">AI · {result.provider} / {result.model}</p>}
        </div>
      )}
    </div>
  );
}
