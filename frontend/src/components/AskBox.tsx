"use client";

import { useState } from "react";

import { ApiError, askAboutData } from "@/lib/api";
import type { AskResult } from "@/lib/types";
import { ui } from "@/lib/ui";

const EXAMPLE = "Which column needs the most work?";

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
    <form onSubmit={(e) => void submit(e)} className={`${ui.panel} flex flex-col gap-3 p-5`}>
      <label htmlFor="ask-question" className="text-lg font-semibold text-ink">
        Ask about this data
      </label>
      <div className="flex flex-wrap gap-2">
        <input
          id="ask-question"
          className={`${ui.input} min-w-0 flex-1`}
          maxLength={500}
          value={question}
          placeholder="Type a question"
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button type="submit" className={ui.primary} disabled={loading || !question.trim()}>
          {loading ? "Asking…" : "Ask"}
        </button>
      </div>
      {!result && !loading && (
        <button type="button" className={`${ui.link} self-start text-left text-sm`} onClick={() => setQuestion(EXAMPLE)}>
          Try: “{EXAMPLE}”
        </button>
      )}
      {error && <p className="text-sm text-fail">{error}</p>}
      {result && (
        <div className="flex flex-col gap-1.5 rounded-md bg-canvas p-3.5">
          <p className="text-[15px] leading-relaxed text-ink">{result.answer || result.message}</p>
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
