"use client";

import { useState } from "react";

import type { Recommendation } from "@/lib/types";
import StatusBadge from "@/components/ui/StatusBadge";

function RowList({ rec }: { rec: Recommendation }) {
  const { rows, count } = rec.finding;
  if (!rows.length) return null;
  return (
    <span>
      {rec.finding.count.toLocaleString()} affected · row{rows.length === 1 ? "" : "s"} {rows.join(", ")}
      {count > rows.length ? " …" : ""}
    </span>
  );
}

/**
 * Suggested fixes (A3) for the findings of the latest report. Each one says what it found,
 * why it suggests the step, and what could go wrong. Nothing changes until the user
 * previews it and approves the preview.
 */
export default function RecommendationsPanel({
  items,
  busy,
  onPreview,
  onDismiss,
}: {
  items: Recommendation[];
  busy: boolean;
  onPreview: (item: Recommendation, alternative?: number) => void;
  onDismiss: (item: Recommendation) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const pending = items.filter((i) => i.decision === "pending");
  const closed = items.filter((i) => i.decision !== "pending");

  if (!items.length) {
    return (
      <p className="text-sm text-ink-2">
        No suggestions: the checks found nothing that a cleaning step can fix or that needs review.
      </p>
    );
  }

  const card = (rec: Recommendation) => {
          const expanded = open === rec.id;
          return (
            <li
              key={rec.id}
              className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4"
              data-testid={`recommendation-${rec.source === "ai" ? "ai-" : ""}${rec.rule_id}`}
            >
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={rec.kind === "fix" ? "fix" : "review"} />
                {rec.source === "ai" && (
                  <span
                    className="inline-flex shrink-0 items-center rounded border border-accent/30 px-1.5 py-0.5 text-xs font-medium text-accent"
                    title={rec.ai ? `Written by ${rec.ai.model}, prompt ${rec.ai.prompt} v${rec.ai.prompt_version}` : undefined}
                  >
                    AI
                  </span>
                )}
                <h4 className="text-sm font-medium text-ink">{rec.title}</h4>
              </div>
              <p className="text-sm text-ink-2">{rec.explanation}</p>
              <p className="text-xs text-muted">
                <RowList rec={rec} />
                {rec.finding.kind === "data_scan" && " · found by scanning the data"}
                {rec.source === "ai" && rec.ai && ` · written by ${rec.ai.model}, checked against your data`}
              </p>

              <button
                type="button"
                onClick={() => setOpen(expanded ? null : rec.id)}
                className="self-start text-xs text-ink-2 underline underline-offset-2"
                aria-expanded={expanded}
              >
                {expanded ? "Hide risks and details" : `Risks and details (${rec.risks.length})`}
              </button>
              {expanded && (
                <div className="flex flex-col gap-2 text-xs text-ink-2">
                  <ul className="list-disc pl-5">
                    {rec.risks.map((risk) => (
                      <li key={risk}>{risk}</li>
                    ))}
                  </ul>
                  {rec.finding.examples.length > 0 && (
                    <ul className="font-mono">
                      {rec.finding.examples.map((example) => (
                        <li key={example}>{example}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-3">
                {rec.kind === "fix" && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onPreview(rec)}
                    className="rounded-md bg-accent px-3 py-1 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-40"
                  >
                    Preview this fix
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onDismiss(rec)}
                  className="rounded-md border border-line-strong px-3 py-1 text-xs text-ink-2 hover:bg-canvas disabled:opacity-40"
                >
                  Dismiss
                </button>
                {rec.rows_removed > 0 && (
                  <span className="text-xs text-warn">
                    removes {rec.rows_removed.toLocaleString()} row(s)
                  </span>
                )}
              </div>

              {rec.alternatives.length > 0 && (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-2">
                  <span>Or:</span>
                  {rec.alternatives.map((alt, index) => (
                    <button
                      key={alt.label}
                      type="button"
                      title={alt.description}
                      disabled={busy}
                      onClick={() => onPreview(rec, index)}
                      className="underline underline-offset-2 hover:text-ink disabled:opacity-40"
                    >
                      {alt.label}
                    </button>
                  ))}
                </div>
              )}
            </li>
          );
  };

  // When the AI wrote a suggestion for a finding, the rule-based one for the same finding is
  // folded away (still available, for comparison) so each problem shows once.
  const findingKey = (r: Recommendation) => `${r.rule_id}|${r.finding.id}|${r.finding.columns.join(",")}`;
  // An AI "review" never hides a rule-based fix: only a fix covers a fix.
  const aiKinds = new Map<string, Set<string>>();
  for (const r of pending.filter((r) => r.source === "ai")) {
    aiKinds.set(findingKey(r), (aiKinds.get(findingKey(r)) ?? new Set()).add(r.kind));
  }
  const folded = (r: Recommendation) =>
    r.source === "rule" && (aiKinds.get(findingKey(r))?.has("fix") || (r.kind === "review" && aiKinds.has(findingKey(r))));
  const ruleVersions = pending.filter(folded);
  const main = pending.filter((r) => !folded(r));
  const fixes = main.filter((r) => r.kind === "fix");
  const reviews = main.filter((r) => r.kind !== "fix");

  return (
    <div className="flex flex-col gap-3">
      {fixes.length === 0 && reviews.length > 0 && (
        <p className="text-sm text-ink-2">Nothing here can be fixed by a cleaning step; the items below need a person to look at them.</p>
      )}
      {fixes.length > 0 && <ul className="flex flex-col gap-3">{fixes.map(card)}</ul>}
      {reviews.length > 0 && (
        <details className="group flex flex-col gap-3" open={reviews.length <= 3}>
          <summary className="cursor-pointer text-sm font-medium text-ink">
            To review ({reviews.length}): a person who knows the data should look at these
          </summary>
          <ul className="mt-3 flex flex-col gap-3">{reviews.map(card)}</ul>
        </details>
      )}
      {ruleVersions.length > 0 && (
        <details className="flex flex-col gap-3" data-testid="rule-versions">
          <summary className="cursor-pointer text-sm font-medium text-ink">
            Rule-based suggestions for the same problems ({ruleVersions.length})
          </summary>
          <ul className="mt-3 flex flex-col gap-3">{ruleVersions.map(card)}</ul>
        </details>
      )}
      {pending.length === 0 && (
        <p className="text-sm text-ink-2">All suggestions for this version are done.</p>
      )}
      {closed.length > 0 && (
        <p className="text-xs text-muted">
          {closed.filter((i) => i.decision === "accepted").length} applied ·{" "}
          {closed.filter((i) => i.decision === "rejected").length} dismissed
        </p>
      )}
    </div>
  );
}
