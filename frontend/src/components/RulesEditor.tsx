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
    <details className="group rounded-md border border-zinc-200 text-sm dark:border-zinc-800">
      <summary className="cursor-pointer select-none px-3 py-2 text-zinc-700 dark:text-zinc-300">
        Quality rules <span className="text-zinc-400">(optional)</span>
        {value.trim() && <span className="ml-2 text-xs text-emerald-600">rules set</span>}
      </summary>
      <div className="flex flex-col gap-2 border-t border-zinc-200 p-3 dark:border-zinc-800">
        <p className="text-xs text-zinc-500">
          Without rules, only duplicate rows and values that do not fit their column&apos;s
          type are checked. Add rules as JSON: required columns, unique keys, ranges, date
          formats and totals. See docs/api-contract.md for every option.
        </p>
        <textarea
          value={value}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
          spellCheck={false}
          rows={value ? 14 : 4}
          placeholder='{ "required_columns": ["category"], "key_columns": ["record_id"] }'
          className="w-full rounded-md border border-zinc-300 bg-white p-2 font-mono text-xs text-zinc-800 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
        />
        <div className="flex gap-3 text-xs">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(JSON.stringify(EXAMPLE_RULES, null, 2))}
            className="text-zinc-600 underline underline-offset-2 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
          >
            Load the rules for quality_records
          </button>
          {value && (
            <button
              type="button"
              disabled={disabled}
              onClick={() => onChange("")}
              className="text-zinc-600 underline underline-offset-2 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
            >
              Clear
            </button>
          )}
        </div>
      </div>
    </details>
  );
}
