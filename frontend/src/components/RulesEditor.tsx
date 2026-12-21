"use client";

import type { AnalysisConfig } from "@/lib/types";

/** The rules for evaluation/fixtures/quality_records.* (same as evaluation/configs/quality_records.json). */
export const EXAMPLE_RULES: AnalysisConfig = {
  record_id_column: "record_id",
  required_columns: ["record_id", "category", "quantity"],
  key_columns: ["record_id"],
  check_duplicate_rows: true,
  range_rules: [{ column: "quantity", min: 0, max: 1000 }],
  date_rules: [{ column: "event_date", format: "%Y-%m-%d" }],
  consistency_rules: [
    {
      name: "line total",
      total_column: "total",
      factor_columns: ["quantity", "unit_price"],
      tolerance: 0.01,
    },
  ],
};

/** Parse the text box. Empty = no rules. Returns an error message for invalid JSON. */
export function parseRules(text: string): { config?: AnalysisConfig; error?: string } {
  if (!text.trim()) return {};
  try {
    const value: unknown = JSON.parse(text);
    if (typeof value !== "object" || value === null || Array.isArray(value)) {
      return { error: "The rules must be a JSON object, e.g. { \"required_columns\": [\"id\"] }." };
    }
    return { config: value as AnalysisConfig };
  } catch (error) {
    return { error: `The rules are not valid JSON: ${(error as Error).message}` };
  }
}

export default function RulesEditor({
  value,
  onChange,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-medium text-ink">
          Rules <span className="font-normal text-muted">(optional)</span>
        </span>
        <span className="flex gap-3 text-xs">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(JSON.stringify(EXAMPLE_RULES, null, 2))}
            className="text-accent hover:underline"
          >
            Use the example rules
          </button>
          {value && (
            <button type="button" disabled={disabled} onClick={() => onChange("")} className="text-muted hover:text-ink">
              Clear
            </button>
          )}
        </span>
      </div>
      <p className="text-xs text-muted">
        Without rules, only repeated rows and values that do not fit their column&apos;s type are checked. Rules add
        required columns, unique keys, ranges, date formats and totals (JSON; every option is in docs/api-contract.md).
      </p>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        spellCheck={false}
        rows={value ? 14 : 4}
        placeholder='{ "required_columns": ["category"], "key_columns": ["record_id"] }'
        className="w-full rounded-md border border-line-strong bg-surface p-2.5 font-mono text-xs text-ink focus:border-accent focus:outline-none"
      />
    </div>
  );
}
