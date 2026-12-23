"use client";

import { useState } from "react";

import { ApiError } from "@/lib/api";
import type { PlanResult } from "@/lib/types";
import { ui } from "@/lib/ui";

const EXAMPLES = ["Remove empty rows", "Trim spaces", "Make all dates YYYY-MM-DD"];

/** Say what to clean in everyday words; a checked plan opens in the preview. */
export default function PlanBox({
  busy,
  plan,
  onPlan,
  extra,
}: {
  busy: boolean;
  extra?: React.ReactNode;
  plan: (text: string) => Promise<PlanResult>;
  onPlan: (result: PlanResult, text: string) => void;
}) {
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const wanted = text.trim();
    if (!wanted) return;
    setLoading(true);
    setMessage(null);
    try {
      const result = await plan(wanted);
      if (result.status === "ok") onPlan(result, wanted);
      else setMessage(result.message ?? "No plan could be made.");
    } catch (err) {
      setMessage(err instanceof ApiError ? err.message : "Could not make a plan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} className={`${ui.panel} flex flex-col gap-3 p-5`}>
      <label htmlFor="plan-request" className="text-[15px] font-semibold text-ink">
        Say what you want to clean
      </label>
      <textarea
        id="plan-request"
        className={ui.input}
        rows={2}
        maxLength={1000}
        value={text}
        placeholder="For example: remove empty rows and trim spaces"
        onChange={(e) => setText(e.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        {EXAMPLES.map((example) => (
          <button
            key={example}
            type="button"
            disabled={busy || loading}
            onClick={() => setText(example)}
            className="rounded-full border border-line-strong px-3 py-1 text-[13px] text-ink-2 transition-colors hover:border-accent hover:text-accent disabled:opacity-40"
          >
            {example}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className={ui.primary} disabled={busy || loading || !text.trim()}>
          {loading ? "Planning…" : "Make a plan"}
        </button>
        <span className="min-w-0 flex-1 text-[13px] text-muted">The AI sees your request and a masked summary, never the file.</span>
      </div>
      {message && (
        <p role="alert" className="rounded-md bg-warn-soft px-3.5 py-2.5 text-sm text-warn">
          {message}
        </p>
      )}
      {extra}
    </form>
  );
}
