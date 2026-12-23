import type { CheckStatus } from "@/lib/types";

/** Status always comes with a word and a shape, never colour alone. */
const STYLE: Record<CheckStatus | "anomaly" | "review" | "fix", { cls: string; label: string; mark: string }> = {
  failed: { cls: "bg-fail-soft text-fail", label: "Failed", mark: "✕" },
  passed: { cls: "bg-pass-soft text-pass", label: "Passed", mark: "✓" },
  skipped: { cls: "bg-canvas text-muted", label: "Skipped", mark: "–" },
  anomaly: { cls: "bg-warn-soft text-warn", label: "Unusual", mark: "!" },
  review: { cls: "bg-warn-soft text-warn", label: "Review only", mark: "!" },
  fix: { cls: "bg-accent-soft text-accent", label: "Fix", mark: "→" },
};

export default function StatusBadge({ status, label }: { status: keyof typeof STYLE; label?: string }) {
  const { cls, label: text, mark } = STYLE[status];
  return (
    <span className={`inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ${cls}`}>
      <span aria-hidden className="text-[10px]">
        {mark}
      </span>
      {label ?? text}
    </span>
  );
}
