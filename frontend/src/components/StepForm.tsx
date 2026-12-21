"use client";

import { useId } from "react";

import type { DateFormat, Step, StepOperation } from "@/lib/types";

/** The 10 operations, in the order of the thesis spec. removes: shown before choosing. */
export const OPERATIONS: { name: StepOperation; label: string; removes: "never" | "always" | "depends" }[] = [
  { name: "remove_duplicates", label: "Remove duplicate rows", removes: "always" },
  { name: "remove_empty_rows", label: "Remove empty rows", removes: "always" },
  { name: "trim_whitespace", label: "Trim whitespace", removes: "never" },
  { name: "change_case", label: "Standardise text case", removes: "never" },
  { name: "replace_values", label: "Replace values", removes: "depends" },
  { name: "handle_missing", label: "Handle missing values", removes: "depends" },
  { name: "convert_type", label: "Convert type", removes: "never" },
  { name: "standardize_dates", label: "Standardise dates", removes: "never" },
  { name: "map_categories", label: "Map category labels", removes: "depends" },
  { name: "rename_drop_columns", label: "Rename or drop columns", removes: "depends" },
];

const DATE_FORMATS: DateFormat[] = [
  "YYYY-MM-DD",
  "YYYY-MM-DD hh:mm:ss",
  "YYYY-MM-DDThh:mm:ss",
  "YYYY-MM-DD hh:mm",
  "DD.MM.YYYY",
  "DD.MM.YYYY hh:mm",
  "DD/MM/YYYY",
  "MM/DD/YYYY",
  "YYYY/MM/DD",
];

/** Everything any operation might need; buildStep() picks the fields of the chosen one. */
export interface Draft {
  operation: StepOperation;
  columns: string[];
  column: string;
  keep: "first" | "last";
  collapse_inner: boolean;
  case: "lower" | "upper" | "title";
  from_value: string;
  to_value: string;
  match_case: boolean;
  strategy: "flag" | "fill" | "drop_rows";
  fill_value: string;
  flag_column: string;
  target: "number" | "date" | "boolean" | "text";
  input_format: DateFormat | "auto";
  output_format: DateFormat;
  mapping: string;
  ignore_case: boolean;
  rename: Record<string, string>;
  drop: string[];
}

export function emptyDraft(columns: string[]): Draft {
  return {
    operation: "remove_duplicates",
    columns: [],
    column: columns[0] ?? "",
    keep: "first",
    collapse_inner: true,
    case: "lower",
    from_value: "",
    to_value: "",
    match_case: true,
    strategy: "flag",
    fill_value: "",
    flag_column: "",
    target: "number",
    input_format: "auto",
    output_format: "YYYY-MM-DD",
    mapping: "",
    ignore_case: false,
    rename: {},
    drop: [],
  };
}

/** "M = Male" per line → {"M": "Male"}. */
function parseMapping(text: string): { mapping: Record<string, string>; error?: string } {
  const mapping: Record<string, string> = {};
  for (const [index, raw] of text.split("\n").entries()) {
    const line = raw.trim();
    if (!line) continue;
    const at = line.indexOf("=");
    if (at <= 0) return { mapping, error: `Line ${index + 1}: write it as "old = new".` };
    const from = line.slice(0, at).trim();
    if (from in mapping) return { mapping, error: `"${from}" appears twice.` };
    mapping[from] = line.slice(at + 1).trim();
  }
  if (Object.keys(mapping).length === 0) return { mapping, error: "Add at least one line: old = new." };
  return { mapping };
}

/** The step to send, or a reason it is not ready. The backend checks everything again. */
export function buildStep(d: Draft): { step?: Step; error?: string } {
  const needColumns = () => (d.columns.length ? null : "Choose at least one column.");
  switch (d.operation) {
    case "remove_duplicates":
      return { step: { operation: d.operation, columns: d.columns.length ? d.columns : null, keep: d.keep } };
    case "remove_empty_rows":
      return { step: { operation: d.operation } };
    case "trim_whitespace":
      return needColumns()
        ? { error: needColumns()! }
        : { step: { operation: d.operation, columns: d.columns, collapse_inner: d.collapse_inner } };
    case "change_case":
      return needColumns()
        ? { error: needColumns()! }
        : { step: { operation: d.operation, columns: d.columns, case: d.case } };
    case "replace_values":
      if (!d.from_value.trim()) return { error: "Enter the value to find." };
      return {
        step: {
          operation: d.operation,
          column: d.column,
          from_value: d.from_value,
          to_value: d.to_value,
          match_case: d.match_case,
        },
      };
    case "handle_missing":
      if (d.strategy === "fill" && !d.fill_value.trim()) return { error: "Enter the value to fill in." };
      return {
        step: {
          operation: d.operation,
          column: d.column,
          strategy: d.strategy,
          ...(d.strategy === "fill" ? { fill_value: d.fill_value } : {}),
          ...(d.strategy === "flag" && d.flag_column.trim() ? { flag_column: d.flag_column.trim() } : {}),
        },
      };
    case "convert_type":
      return { step: { operation: d.operation, column: d.column, target: d.target } };
    case "standardize_dates":
      return {
        step: {
          operation: d.operation,
          column: d.column,
          input_format: d.input_format,
          output_format: d.output_format,
        },
      };
    case "map_categories": {
      const { mapping, error } = parseMapping(d.mapping);
      return error
        ? { error }
        : { step: { operation: d.operation, column: d.column, mapping, ignore_case: d.ignore_case } };
    }
    case "rename_drop_columns": {
      const rename = Object.fromEntries(
        Object.entries(d.rename)
          .map(([old, name]) => [old, name.trim()] as const)
          .filter(([old, name]) => name && name !== old && !d.drop.includes(old)),
      );
      if (!Object.keys(rename).length && !d.drop.length) return { error: "Rename or drop at least one column." };
      return { step: { operation: d.operation, rename, drop: d.drop } };
    }
  }
}

// ---------------------------------------------------------------- small inputs

const inputClass =
  "rounded-md border border-line-strong bg-surface px-2 py-1 text-sm text-ink";

/** A label linked to its input by id, so the input's accessible name is exactly the label. */
function Field({ label, children }: { label: string; children: (id: string) => React.ReactNode }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1 text-xs text-ink-2">
      <label htmlFor={id}>{label}</label>
      {children(id)}
    </div>
  );
}

function Select<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <Field label={label}>
      {(id) => (
        <select id={id} value={value} onChange={(e) => onChange(e.target.value as T)} className={inputClass}>
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

function Check({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center gap-2 text-xs text-ink-2">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}

function ColumnPicker({
  label,
  columns,
  selected,
  onChange,
}: {
  label: string;
  columns: string[];
  selected: string[];
  onChange: (value: string[]) => void;
}) {
  const toggle = (name: string) =>
    onChange(selected.includes(name) ? selected.filter((c) => c !== name) : [...selected, name]);
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="text-xs text-ink-2">{label}</legend>
      <div className="flex flex-wrap gap-1.5">
        {columns.map((name) => {
          const on = selected.includes(name);
          return (
            <button
              key={name}
              type="button"
              aria-pressed={on}
              onClick={() => toggle(name)}
              className={`rounded-full border px-2.5 py-0.5 font-mono text-xs ${
                on
                  ? "border-accent bg-accent text-white"
                  : "border-line-strong text-ink-2 hover:bg-canvas"
              }`}
            >
              {name}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

// ---------------------------------------------------------------- the form

/** Choose an operation and its parameters for the columns of the current version. */
export default function StepForm({
  columns,
  draft,
  onChange,
}: {
  columns: string[];
  draft: Draft;
  onChange: (draft: Draft) => void;
}) {
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => onChange({ ...draft, [key]: value });
  const column = (
    <Select
      label="Column"
      value={draft.column}
      options={columns.map((c) => ({ value: c, label: c }))}
      onChange={(v) => set("column", v)}
    />
  );
  const info = OPERATIONS.find((o) => o.name === draft.operation)!;

  return (
    <div className="flex flex-col gap-3">
      <Field label="Operation">
        {(id) => (
        <select
          id={id}
          value={draft.operation}
          onChange={(e) => onChange({ ...draft, operation: e.target.value as StepOperation })}
          className={inputClass}
        >
          {OPERATIONS.map((o) => (
            <option key={o.name} value={o.name}>
              {o.label}
              {o.removes === "always" ? " (removes rows)" : ""}
            </option>
          ))}
        </select>
        )}
      </Field>
      {info.removes !== "never" && (
        <p className="text-xs text-warn">
          {info.removes === "always"
            ? "This operation removes rows. You will see which ones before anything changes."
            : "Some settings of this operation remove data. The preview will say so."}
        </p>
      )}

      {draft.operation === "remove_duplicates" && (
        <>
          <ColumnPicker
            label="Compare only these columns (none selected = every column)"
            columns={columns}
            selected={draft.columns}
            onChange={(v) => set("columns", v)}
          />
          <Select
            label="Keep"
            value={draft.keep}
            options={[
              { value: "first", label: "the first row" },
              { value: "last", label: "the last row" },
            ]}
            onChange={(v) => set("keep", v)}
          />
        </>
      )}

      {draft.operation === "remove_empty_rows" && (
        <p className="text-xs text-muted">Removes rows in which every cell is empty or only spaces.</p>
      )}

      {draft.operation === "trim_whitespace" && (
        <>
          <ColumnPicker label="Columns" columns={columns} selected={draft.columns} onChange={(v) => set("columns", v)} />
          <Check
            label="Also turn repeated spaces inside a value into one"
            checked={draft.collapse_inner}
            onChange={(v) => set("collapse_inner", v)}
          />
        </>
      )}

      {draft.operation === "change_case" && (
        <>
          <ColumnPicker label="Columns" columns={columns} selected={draft.columns} onChange={(v) => set("columns", v)} />
          <Select
            label="Case"
            value={draft.case}
            options={[
              { value: "lower", label: "lower case" },
              { value: "upper", label: "UPPER CASE" },
              { value: "title", label: "Title Case" },
            ]}
            onChange={(v) => set("case", v)}
          />
        </>
      )}

      {draft.operation === "replace_values" && (
        <>
          {column}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Find the whole value">
              {(id) => <input id={id} value={draft.from_value} onChange={(e) => set("from_value", e.target.value)} className={inputClass} />}
            </Field>
            <Field label="Replace with (empty = make the cell empty)">
              {(id) => <input id={id} value={draft.to_value} onChange={(e) => set("to_value", e.target.value)} className={inputClass} />}
            </Field>
          </div>
          <Check label="Match upper and lower case exactly" checked={draft.match_case} onChange={(v) => set("match_case", v)} />
        </>
      )}

      {draft.operation === "handle_missing" && (
        <>
          {column}
          <Select
            label="What to do with empty cells"
            value={draft.strategy}
            options={[
              { value: "flag", label: "Mark them in a new true/false column" },
              { value: "fill", label: "Fill them with a fixed value" },
              { value: "drop_rows", label: "Remove the rows" },
            ]}
            onChange={(v) => set("strategy", v)}
          />
          {draft.strategy === "fill" && (
            <Field label="Value to fill in (no guessing: the same value everywhere)">
              {(id) => <input id={id} value={draft.fill_value} onChange={(e) => set("fill_value", e.target.value)} className={inputClass} />}
            </Field>
          )}
          {draft.strategy === "flag" && (
            <Field label={`New column name (default ${draft.column}_missing)`}>
              {(id) => <input id={id} value={draft.flag_column} onChange={(e) => set("flag_column", e.target.value)} className={inputClass} />}
            </Field>
          )}
        </>
      )}

      {draft.operation === "convert_type" && (
        <>
          {column}
          <Select
            label="Convert to"
            value={draft.target}
            options={[
              { value: "number", label: "number" },
              { value: "date", label: "date (YYYY-MM-DD)" },
              { value: "boolean", label: "true / false" },
              { value: "text", label: "text" },
            ]}
            onChange={(v) => set("target", v)}
          />
          <p className="text-xs text-muted">Values that do not fit are listed in the preview and stay unchanged.</p>
        </>
      )}

      {draft.operation === "standardize_dates" && (
        <>
          {column}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Select
              label="Read dates as"
              value={draft.input_format}
              options={[
                { value: "auto" as const, label: "automatic (day before month)" },
                ...DATE_FORMATS.map((f) => ({ value: f, label: f })),
              ]}
              onChange={(v) => set("input_format", v)}
            />
            <Select
              label="Write dates as"
              value={draft.output_format}
              options={DATE_FORMATS.map((f) => ({ value: f, label: f }))}
              onChange={(v) => set("output_format", v)}
            />
          </div>
        </>
      )}

      {draft.operation === "map_categories" && (
        <>
          {column}
          <Field label="One mapping per line: old = new">
            {(id) => (
            <textarea
              id={id}
              value={draft.mapping}
              onChange={(e) => set("mapping", e.target.value)}
              rows={4}
              spellCheck={false}
              placeholder={"M = Male\nF = Female"}
              className={`${inputClass} font-mono text-xs`}
            />
            )}
          </Field>
          <Check label="Ignore upper and lower case" checked={draft.ignore_case} onChange={(v) => set("ignore_case", v)} />
        </>
      )}

      {draft.operation === "rename_drop_columns" && (
        <table className="text-left text-xs">
          <thead className="text-muted">
            <tr>
              <th className="py-1 pr-3 font-medium">Column</th>
              <th className="py-1 pr-3 font-medium">New name</th>
              <th className="py-1 font-medium">Drop</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((name) => (
              <tr key={name}>
                <td className="py-1 pr-3 font-mono">{name}</td>
                <td className="py-1 pr-3">
                  <input
                    value={draft.rename[name] ?? ""}
                    disabled={draft.drop.includes(name)}
                    placeholder="keep the name"
                    onChange={(e) => set("rename", { ...draft.rename, [name]: e.target.value })}
                    className={`${inputClass} w-40 py-0.5 text-xs`}
                  />
                </td>
                <td className="py-1">
                  <input
                    type="checkbox"
                    aria-label={`Drop ${name}`}
                    checked={draft.drop.includes(name)}
                    onChange={(e) =>
                      set("drop", e.target.checked ? [...draft.drop, name] : draft.drop.filter((c) => c !== name))
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
