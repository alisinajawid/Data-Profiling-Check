"use client";

import { useState } from "react";

import type { Recommendation } from "@/lib/types";
import StatusBadge from "@/components/ui/StatusBadge";
import { plainFormat, plural, ui } from "@/lib/ui";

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
        className={`${ui.panel} flex flex-col gap-3 p-5`}
        data-testid={`recommendation-${rec.source === "ai" ? "ai-" : ""}${rec.rule_id}`}
      >
        <div className="flex flex-wrap items-center gap-2">
          {rec.kind !== "fix" && <StatusBadge status="review" />}
          {rec.source === "ai" && (
            <span
              className="inline-flex shrink-0 items-center rounded border border-accent/30 px-1.5 py-0.5 text-xs font-medium text-accent"
              title={rec.ai ? `Written by ${rec.ai.model}, prompt ${rec.ai.prompt} v${rec.ai.prompt_version}` : undefined}
            >
              AI
            </span>
          )}
          <h4 className="text-[15px] font-semibold text-ink">{plainFormat(rec.title)}</h4>
          {rec.rows_removed > 0 && (
            <span className="rounded bg-warn-soft px-1.5 py-0.5 text-xs font-medium text-warn">
              removes {plural(rec.rows_removed, "row")}
            </span>
          )}
        </div>
        <p className="text-sm leading-relaxed text-ink-2">{plainFormat(rec.explanation)}</p>

        <div className="flex flex-wrap items-center gap-2">
          {rec.kind === "fix" && (
            <button type="button" disabled={busy} onClick={() => onPreview(rec)} className={ui.primary}>
              Preview this fix
            </button>
          )}
          <button type="button" disabled={busy} onClick={() => onDismiss(rec)} className={ui.ghost}>
            Dismiss
          </button>
          <button type="button" onClick={() => setOpen(expanded ? null : rec.id)} className={`${ui.ghost} sm:ml-auto`} aria-expanded={expanded}>
            {expanded ? "Hide details" : "Details and risks"}
          </button>
        </div>

        {rec.alternatives.length > 0 && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
            <span className="text-muted">Or instead:</span>
            {rec.alternatives.map((alt, index) => (
              <button
                key={alt.label}
                type="button"
                title={alt.description}
                disabled={busy}
                onClick={() => onPreview(rec, index)}
                className={`${ui.link} text-left disabled:opacity-40`}
              >
                {alt.label}
              </button>
            ))}
          </div>
        )}

        {expanded && (
          <div className="flex flex-col gap-2 rounded-md bg-canvas px-4 py-3 text-sm text-ink-2">
            <p className="text-muted">
              <RowList rec={rec} />
              {rec.finding.kind === "data_scan" && " · found by scanning the data"}
              {rec.source === "ai" && rec.ai && ` · written by ${rec.ai.model}, checked against your data`}
            </p>
            {rec.risks.length > 0 && (
              <ul className="list-disc pl-5">
                {rec.risks.map((risk) => (
                  <li key={risk}>{risk}</li>
                ))}
              </ul>
            )}
            {rec.finding.examples.length > 0 && (
              <ul className="font-mono text-[13px] break-words">
                {rec.finding.examples.map((example) => (
                  <li key={example}>{example}</li>
                ))}
              </ul>
            )}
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
            For you to check by hand ({reviews.length})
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
        <p className="text-sm text-muted">
          {closed.filter((i) => i.decision === "accepted").length} applied ·{" "}
          {closed.filter((i) => i.decision === "rejected").length} dismissed
        </p>
      )}
    </div>
  );
}
