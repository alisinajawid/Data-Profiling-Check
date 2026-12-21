/**
 * The dataset as a small grid: columns left to right, rows top to bottom (grouped into bands
 * when there are many). A cell is marked where a check failed or a value looks unusual, so
 * you see at a glance where the problems sit. Row-level problems (duplicates, empty rows)
 * are marked in the "Row" lane.
 */
import type { AnalysisReport } from "@/lib/types";

export interface CellMark {
  row: number; // 1-based data row
  column: string | null; // null = the whole row
  kind: "fail" | "anomaly";
  text: string;
}

export function marksFromReport(report: AnalysisReport): CellMark[] {
  const marks: CellMark[] = [];
  for (const check of report.quality_checks) {
    if (check.status !== "failed") continue;
    for (const e of check.evidence) {
      marks.push({ row: e.row_number, column: e.column ?? check.column, kind: "fail", text: check.rule });
    }
  }
  for (const result of report.anomalies) {
    for (const flag of result.flags) {
      marks.push({ row: flag.row_number, column: flag.column, kind: "anomaly", text: `unusual value ${flag.value ?? ""}`.trim() });
    }
  }
  return marks;
}

const MAX_BANDS = 28;
const MAX_COLUMNS = 16;

export default function CellMap({
  columns,
  rowCount,
  marks,
  caption,
}: {
  columns: string[];
  rowCount: number;
  marks: CellMark[];
  caption?: React.ReactNode;
}) {
  const shown = columns.slice(0, MAX_COLUMNS);
  const bands = Math.max(1, Math.min(rowCount, MAX_BANDS));
  const perBand = Math.ceil(Math.max(rowCount, 1) / bands);
  const lanes: (string | null)[] = [null, ...shown];

  // band -> lane -> notes
  const grid = new Map<string, { kind: "fail" | "anomaly"; notes: string[] }>();
  for (const mark of marks) {
    const lane = mark.column === null ? null : shown.includes(mark.column) ? mark.column : undefined;
    if (lane === undefined) continue;
    const band = Math.min(bands - 1, Math.floor((mark.row - 1) / perBand));
    const key = `${band}|${lane ?? ""}`;
    const cell = grid.get(key) ?? { kind: mark.kind, notes: [] };
    if (mark.kind === "fail") cell.kind = "fail";
    cell.notes.push(`row ${mark.row}: ${mark.text}`);
    grid.set(key, cell);
  }

  const bandLabel = (band: number) => {
    const from = band * perBand + 1;
    const to = Math.min(rowCount, (band + 1) * perBand);
    return from === to ? `Row ${from}` : `Rows ${from}–${to}`;
  };

  return (
    <figure className="flex flex-col gap-3">
      <div className="overflow-x-auto">
        <div
          className="grid gap-[3px]"
          style={{ gridTemplateColumns: `2rem repeat(${shown.length}, minmax(1rem, 1fr))` }}
          role="img"
          aria-label={`Map of ${rowCount} rows and ${columns.length} columns with ${marks.length} problem cells marked`}
        >
          {lanes.map((lane) => (
            <div
              key={`h-${lane ?? "row"}`}
              className="truncate pb-1 font-mono text-[10.5px] text-muted"
              title={lane ?? "Problems that concern a whole row"}
            >
              {lane ?? "Row"}
            </div>
          ))}
          {Array.from({ length: bands }, (_, band) =>
            lanes.map((lane) => {
              const cell = grid.get(`${band}|${lane ?? ""}`);
              const cls = cell
                ? cell.kind === "fail"
                  ? "bg-fail"
                  : "bg-warn"
                : lane === null
                  ? "bg-canvas"
                  : "bg-[#edf0f4]";
              const title = cell
                ? `${bandLabel(band)} · ${lane ?? "whole row"}\n${cell.notes.slice(0, 4).join("\n")}${cell.notes.length > 4 ? "\n…" : ""}`
                : `${bandLabel(band)} · ${lane ?? "whole row"}: no problem found`;
              return <div key={`${band}-${lane ?? "row"}`} className={`h-[10px] rounded-[2px] ${cls}`} title={title} />;
            }),
          )}
        </div>
      </div>
      <figcaption className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-muted">
        <span className="flex flex-wrap gap-x-4 gap-y-1">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-fail" aria-hidden /> Failed a check
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-warn" aria-hidden /> Unusual value
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-[#edf0f4] ring-1 ring-line" aria-hidden /> No problem found
          </span>
        </span>
        <span>
          {caption ??
            (perBand > 1 ? `Each line is ${perBand} rows.` : "Each line is one row.") +
              (columns.length > MAX_COLUMNS ? ` First ${MAX_COLUMNS} of ${columns.length} columns.` : "")}
        </span>
      </figcaption>
    </figure>
  );
}
