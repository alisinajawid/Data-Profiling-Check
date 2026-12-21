import type { CellValue, StepPreview } from "@/lib/types";

function Cell({ value }: { value: CellValue }) {
  return value === null ? (
    <span className="text-faint">(empty)</span>
  ) : (
    // A shaded box, so spaces at the start or end of a value are visible.
    <span className="whitespace-pre rounded bg-canvas px-0.5 font-mono">{String(value)}</span>
  );
}

function More({ shown, total, what }: { shown: number; total: number; what: string }) {
  if (total <= shown) return null;
  return (
    <p className="text-xs text-muted">
      Showing {shown} of {total.toLocaleString()} {what}.
    </p>
  );
}

/** What one step would do: counts, examples of changed cells, removed rows and problems. */
export default function PreviewView({ step }: { step: StepPreview }) {
  const facts = [
    step.rows_removed > 0 && `${step.rows_removed.toLocaleString()} row(s) removed`,
    step.cells_changed > 0 && `${step.cells_changed.toLocaleString()} cell(s) changed`,
    step.columns_added.length > 0 && `added ${step.columns_added.join(", ")}`,
    step.columns_removed.length > 0 && `dropped ${step.columns_removed.join(", ")}`,
    Object.keys(step.columns_renamed).length > 0 &&
      `renamed ${Object.entries(step.columns_renamed)
        .map(([a, b]) => `${a} → ${b}`)
        .join(", ")}`,
  ].filter(Boolean);

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-ink">{step.summary}</p>
      <p className="text-xs text-ink-2">
        {step.rows_before.toLocaleString()} → {step.rows_after.toLocaleString()} rows ·{" "}
        {facts.length ? facts.join(" · ") : "nothing would change"}
      </p>

      {step.removes_data && (
        <p className="rounded-md border border-warn/25 bg-warn-soft p-2 text-xs text-warn">
          This step removes data. The original upload (version 1) is always kept, but the new
          version will not contain what is listed below.
        </p>
      )}

      {step.changes.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-muted">
              <tr>
                <th className="py-1 pr-3 font-medium">Row</th>
                <th className="py-1 pr-3 font-medium">Column</th>
                <th className="py-1 pr-3 font-medium">Before</th>
                <th className="py-1 font-medium">After</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink-2">
              {step.changes.map((c, i) => (
                <tr key={`${c.row_number}-${c.column}-${i}`}>
                  <td className="py-1 pr-3 tabular-nums">{c.row_number}</td>
                  <td className="py-1 pr-3 font-mono">{c.column}</td>
                  <td className="py-1 pr-3 text-fail">
                    <Cell value={c.before} />
                  </td>
                  <td className="py-1 text-pass">
                    <Cell value={c.after} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <More shown={step.changes.length} total={step.cells_changed} what="changed cells" />
        </div>
      )}

      {step.removed_rows.length > 0 && (
        <div className="overflow-x-auto">
          <p className="mb-1 text-xs font-medium text-ink-2">Rows that would be removed</p>
          <table className="w-full text-left text-xs">
            <thead className="text-muted">
              <tr>
                <th className="py-1 pr-3 font-medium">Row</th>
                {step.columns_before.map((c) => (
                  <th key={c} className="py-1 pr-3 font-mono font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink-2">
              {step.removed_rows.map((r) => (
                <tr key={r.row_number}>
                  <td className="py-1 pr-3 tabular-nums">{r.row_number}</td>
                  {step.columns_before.map((c) => (
                    <td key={c} className="py-1 pr-3">
                      <Cell value={r.values[c] ?? null} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <More shown={step.removed_rows.length} total={step.rows_removed} what="removed rows" />
        </div>
      )}

      {step.problem_count > 0 && (
        <div className="flex flex-col gap-1">
          <p className="text-xs font-medium text-ink-2">
            {step.problem_count.toLocaleString()} value(s) cannot be converted and will stay as they are
          </p>
          <ul className="text-xs text-ink-2">
            {step.problems.map((p, i) => (
              <li key={`${p.row_number}-${i}`}>
                row {p.row_number}: <Cell value={p.value} /> — {p.reason}
              </li>
            ))}
          </ul>
          <More shown={step.problems.length} total={step.problem_count} what="values" />
        </div>
      )}
    </div>
  );
}
