"use client";

import type { AIRun, AIStatus } from "@/lib/types";
import { Notice } from "@/components/ui/PageHeader";
import { plural, ui } from "@/lib/ui";

const PROVIDER_NAMES: Record<string, string> = {
  groq: "Groq",
  gemini: "Google Gemini",
  openrouter: "OpenRouter",
  ollama: "a local Ollama model",
  fake: "the offline demo model",
};

export function providerName(name: string | null | undefined): string {
  if (!name) return "the AI provider";
  return PROVIDER_NAMES[name] ?? name;
}

/**
 * The "Ask AI" part of the Clean tab (A5): the button, what gets sent, and the outcome of
 * the last request, including suggestions the safety checks blocked and why.
 */
export default function AISuggestions({
  status,
  run,
  loading,
  busy,
  onAsk,
}: {
  status: AIStatus | null;
  run: AIRun | null;
  loading: boolean;
  busy: boolean;
  onAsk: () => void;
}) {
  if (!status?.enabled) return null; // no provider set up on this server: rule-based only
  const next = status.providers.find((p) => p.state === "ready") ?? status.providers.find((p) => p.state !== "missing_key");
  const asked = run !== null && run.status !== "unavailable";

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4" data-testid="ai-suggestions">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex max-w-prose flex-col gap-1">
          <p className="text-sm font-medium text-ink">AI suggestions</p>
          <p className="text-xs text-muted">
            Sends {providerName(run?.provider ?? next?.name)} a summary: column names, counts and masked examples, never
            the file. Every AI step is checked against your data before you see it.
          </p>
        </div>
        {!asked && (
          <button type="button" className={`${ui.secondary} ${ui.small}`} disabled={busy || loading} onClick={onAsk}>
            {loading ? "The AI is reading the findings…" : run?.status === "unavailable" ? "Try the AI again" : "Ask AI"}
          </button>
        )}
      </div>
      {loading && <p className="text-xs text-muted">This can take up to a minute on a free AI plan.</p>}
      {run && !loading && <RunOutcome run={run} />}
    </div>
  );
}

function RunOutcome({ run }: { run: AIRun }) {
  const name = providerName(run.provider);
  const by = `${name.charAt(0).toUpperCase()}${name.slice(1)} (${run.model})`;
  if (run.status === "unavailable") {
    return (
      <Notice tone="warn">
        The AI is not available right now, so the suggestions below are the rule-based ones. You can try the AI again
        later.
      </Notice>
    );
  }
  if (run.status === "no_suggestions") {
    return <p className="text-sm text-ink-2">{by} had nothing to add for these findings.</p>;
  }
  const blocked = run.blocked.length;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-ink-2">
        {run.accepted > 0
          ? `${by} wrote ${plural(run.accepted, "suggestion")}, marked AI below.`
          : `None of the ${plural(run.suggested, "suggestion")} from ${name} (${run.model}) passed the safety checks, so none are shown.`}
        {blocked > 0 && run.accepted > 0 && ` ${plural(blocked, "other suggestion")} did not pass the safety checks.`}
      </p>
      {blocked > 0 && (
        <details className="text-xs text-ink-2" data-testid="ai-blocked">
          <summary className="cursor-pointer text-ink">Why {blocked === 1 ? "one was" : `${blocked} were`} blocked</summary>
          <ul className="mt-2 flex flex-col gap-2">
            {run.blocked.map((item, index) => (
              <li key={`${item.finding_id}-${index}`} className="rounded-md border border-line bg-canvas px-3 py-2">
                <p className="font-medium text-ink">{item.title}</p>
                <ul className="mt-1 list-disc pl-4">
                  {item.reasons.map((reason) => (
                    <li key={reason.code + reason.message}>{reason.message}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
