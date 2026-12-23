import type { CellValue, StepPreview } from "@/lib/types";
import { plainFormat, plural } from "@/lib/ui";

function Cell({ value }: { value: CellValue }) {
  return value === null ? (
    <span className="text-faint">(empty)</span>
  ) : (
    // A shaded box, so spaces at the start or end of a value are visible.
    <span className="whitespace-pre rounded bg-canvas px-1 py-0.5 font-mono">{String(value)}</span>
  );
}

function More({ shown, total, what }: { shown: number; total: number; what: string }) {
  if (total <= shown) return null;
  return (
    <p className="text-[13px] text-muted">
      Showing {shown} of {total.toLocaleString()} {what}.
    </p>
  );
}

/** What one step would do: counts, examples of changed cells, removed rows and problems. */
export default function PreviewView({ step, position }: { step: StepPreview; position?: string }) {
  const facts = [
    step.rows_removed > 0 && `${plural(step.rows_removed, "row")} removed`,
    step.cells_changed > 0 && `${plural(step.cells_changed, "cell")} changed`,
    step.columns_added.length > 0 && `added ${step.columns_added.join(", ")}`,
    step.columns_removed.length > 0 && `dropped ${step.columns_removed.join(", ")}`,
    Object.keys(step.columns_renamed).length > 0 &&
      `renamed ${Object.entries(step.columns_renamed)
        .map(([a, b]) => `${a} → ${b}`)
        .join(", ")}`,
  ].filter(Boolean);

  return (
    <div className="flex flex-col gap-3 not-first:border-t not-first:border-line not-first:pt-5">
      <div>
        {position && <p className="text-[13px] font-medium text-accent">{position}</p>}
        <p className="text-sm text-ink">{plainFormat(step.summary)}</p>
        <p className="tabular mt-1 text-sm text-muted">
          {facts.length ? facts.join(" · ") : "Nothing would change"}
          {step.rows_removed > 0 && ` (${step.rows_before.toLocaleString()} → ${step.rows_after.toLocaleString()})`}
        </p>
      </div>

      {step.removes_data && (
        <p className="rounded-md bg-warn-soft px-3.5 py-2.5 text-sm text-warn">
          This step removes data. Your original file is always kept as version 1.
        </p>
      )}

      {step.changes.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead className="text-muted">
              <tr>
                <th className="py-1.5 pr-4 font-medium">Row</th>
                <th className="py-1.5 pr-4 font-medium">Column</th>
                <th className="py-1.5 pr-4 font-medium">Before</th>
                <th className="py-1.5 font-medium">After</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink-2">
              {step.changes.map((c, i) => (
                <tr key={`${c.row_number}-${c.column}-${i}`}>
                  <td className="py-1.5 pr-4 tabular-nums">{c.row_number}</td>
                  <td className="py-1.5 pr-4 font-mono">{c.column}</td>
                  <td className="py-1.5 pr-4 text-fail">
                    <Cell value={c.before} />
                  </td>
                  <td className="py-1.5 text-pass">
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
          <p className="mb-1 text-sm font-medium text-ink-2">Rows that would be removed</p>
          <table className="w-full text-left text-[13px]">
            <thead className="text-muted">
              <tr>
                <th className="py-1.5 pr-4 font-medium">Row</th>
                {step.columns_before.map((c) => (
                  <th key={c} className="py-1.5 pr-4 font-mono font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink-2">
              {step.removed_rows.map((r) => (
                <tr key={r.row_number}>
                  <td className="py-1.5 pr-4 tabular-nums">{r.row_number}</td>
                  {step.columns_before.map((c) => (
                    <td key={c} className="py-1.5 pr-4">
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
          <p className="text-sm font-medium text-ink-2">
            {plural(step.problem_count, "value")} cannot be converted and will stay as they are
          </p>
          <ul className="text-sm text-ink-2">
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
