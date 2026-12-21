"use client";

import { useState } from "react";

import { ApiError } from "@/lib/api";
import type { PlanResult } from "@/lib/types";
import { ui } from "@/lib/ui";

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
    <form onSubmit={(e) => void submit(e)} className={`${ui.panel} flex flex-col gap-2 p-4`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <label htmlFor="plan-request" className="text-[15px] font-semibold text-ink">
          Say what you want to clean
        </label>
        <span className={ui.hint}>AI plan · checked by code · you approve</span>
      </div>
      <textarea
        id="plan-request"
        className={ui.input}
        rows={2}
        maxLength={1000}
        value={text}
        placeholder="Remove duplicates and make all dates YYYY-MM-DD"
        onChange={(e) => setText(e.target.value)}
      />
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className={`${ui.primary} ${ui.small}`} disabled={busy || loading || !text.trim()}>
          {loading ? "Planning…" : "Make a plan"}
        </button>
        <span className={ui.hint}>
          Your request and a masked summary go to the AI provider, never the file. Nothing changes until you approve.
        </span>
      </div>
      {message && <p className="text-sm text-fail">{message}</p>}
      {extra}
    </form>
  );
}
