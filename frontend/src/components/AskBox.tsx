"use client";

import { useState } from "react";

import { ApiError, askAboutData } from "@/lib/api";
import type { AskResult } from "@/lib/types";
import { ui } from "@/lib/ui";

/** A question about the data, answered from the report summary (never the rows). */
export default function AskBox({ datasetId }: { datasetId: string }) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<AskResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError(null);
    try {
      setResult((await askAboutData(datasetId, question.trim())).data);
    } catch (err) {
      setResult(null);
      setError(err instanceof ApiError ? err.message : "Could not get an answer.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} className={`${ui.panel} flex flex-col gap-2 p-4`}>
      <label htmlFor="ask-question" className={ui.label}>
        Ask about this data
      </label>
      <div className="flex flex-wrap gap-2">
        <input
          id="ask-question"
          className={`${ui.input} min-w-0 flex-1`}
          maxLength={500}
          value={question}
          placeholder="Which column has the most problems?"
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button type="submit" className={`${ui.primary} ${ui.small}`} disabled={loading || !question.trim()}>
          {loading ? "Asking…" : "Ask"}
        </button>
      </div>
      {error && <p className="text-sm text-fail">{error}</p>}
      {result && (
        <div className="flex flex-col gap-1">
          <p className="text-sm text-ink">{result.answer || result.message}</p>
          {result.model && (
            <p className={ui.hint}>
              AI answer from a summary of the checks · {result.provider} / {result.model} · it can be wrong, so check the tabs
            </p>
          )}
        </div>
      )}
    </form>
  );
}
