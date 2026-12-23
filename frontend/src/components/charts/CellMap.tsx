"use client";

/**
 * The dataset as a small grid: columns left to right, rows top to bottom (grouped into bands
 * when there are many). A cell is marked where a check failed or a value looks unusual, so
 * you see at a glance where the problems sit. Row-level problems (duplicates, empty rows)
 * are marked in the "Row" lane.
 */
import { useState } from "react";

import type { AnalysisReport } from "@/lib/types";
import { plainFormat } from "@/lib/ui";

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
      marks.push({ row: e.row_number, column: e.column ?? check.column, kind: "fail", text: plainFormat(check.rule) });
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
  compact = false,
}: {
  columns: string[];
  rowCount: number;
  marks: CellMark[];
  caption?: React.ReactNode;
  /** The small version for the home page: no row numbers and no detail line. */
  compact?: boolean;
}) {
  const [active, setActive] = useState<string | null>(null);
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

  const picked = active === null ? undefined : grid.get(active);
  const cut = active?.indexOf("|") ?? 0; // a column name may contain "|" too
  const pickedBand = active?.slice(0, cut);
  const pickedLane = active?.slice(cut + 1);

  return (
    <figure className="flex flex-col gap-3">
      {!compact && marks.length > 0 && (
        <div aria-live="polite" className="min-h-[4.25rem] rounded-md bg-canvas px-3.5 py-2.5 text-sm">
          {picked ? (
            <>
              <p className="font-medium text-ink">
                {bandLabel(Number(pickedBand))} · <span className="font-mono text-[13px]">{pickedLane || "whole row"}</span>
              </p>
              <ul className="mt-0.5 text-ink-2">
                {[...new Set(picked.notes)].slice(0, 3).map((note) => (
                  <li key={note} className="first-letter:uppercase">
                    {note}
                  </li>
                ))}
                {picked.notes.length > 3 && <li className="text-muted">and {picked.notes.length - 3} more</li>}
              </ul>
            </>
          ) : (
            <p className="text-muted">Point at a coloured cell, or tap it, to see the row and the reason.</p>
          )}
        </div>
      )}
      <div className="overflow-x-auto">
        <div
          className="grid gap-[3px]"
          style={{ gridTemplateColumns: `${compact ? 2 : 2.75}rem repeat(${shown.length}, minmax(1rem, 1fr))` }}
          role="img"
          aria-label={`Map of ${rowCount} rows and ${columns.length} columns with ${marks.length} problem cells marked`}
        >
          {lanes.map((lane) => (
            <div
              key={`h-${lane ?? "row"}`}
              className={`truncate font-mono text-muted ${compact ? "pb-1 text-[10.5px]" : "pb-1.5 text-xs"}`}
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
              const key = `${band}|${lane ?? ""}`;
              if (compact) return <div key={key} className={`h-[10px] rounded-[2px] ${cls}`} title={title} />;
              return (
                <div
                  key={key}
                  className={`tabular h-[14px] rounded-[3px] px-1 text-[10px] leading-[14px] ${cls} ${
                    cell ? "cursor-pointer text-white" : "text-muted"
                  } ${active === key ? "ring-2 ring-ink ring-offset-1" : ""}`}
                  onMouseEnter={() => cell && setActive(key)}
                  onClick={() => cell && setActive(key)}
                >
                  {lane === null ? band * perBand + 1 : null}
                </div>
              );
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
