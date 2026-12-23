"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import BarList from "@/components/charts/BarList";
import CellMap, { type CellMark, marksFromReport } from "@/components/charts/CellMap";
import CheckBars from "@/components/charts/CheckBars";
import AskBox from "@/components/AskBox";
import { useDataset } from "@/components/dataset/DatasetContext";
import { Notice, PageBody } from "@/components/ui/PageHeader";
import Stat from "@/components/ui/Stat";
import { generateRecommendations } from "@/lib/api";
import type { AnalysisReport } from "@/lib/types";
import { plural, ui } from "@/lib/ui";

export default function OverviewPage() {
  const { dataset, report, runChecks, checking } = useDataset();
  const base = `/app/datasets/${dataset.id}`;
  const active = dataset.status === "active";
  const { marks: scans, scanning } = useScanMarks();

  if (!report) {
    return (
      <PageBody>
        <div className={`${ui.panel} flex flex-col items-start gap-3 p-6`}>
          <h2 className="text-lg font-semibold">The checks have not run yet</h2>
          <p className="text-sm text-muted">Run them to see the profile, the quality checks and unusual values.</p>
          {active && (
            <button type="button" className={ui.primary} disabled={checking} onClick={() => void runChecks()}>
              {checking ? "Running the checks…" : "Run the checks"}
            </button>
          )}
        </div>
      </PageBody>
    );
  }

  const latest = dataset.analyses[0];
  const outdated = latest && latest.version_number !== dataset.current_version;
  const { summary, profile } = report;
  const passed = report.quality_checks.filter((c) => c.status === "passed").length;
  const evaluated = report.quality_checks.filter((c) => c.status !== "skipped").length;
  const formatting = new Set(scans.map((m) => `${m.row}|${m.column}`)).size;
  // A cell that a check and the scan both found counts once.
  const failedCells = new Set(marksFromReport(report).filter((m) => m.kind === "fail").map((m) => `${m.row}|${m.column}`));
  const problems =
    summary.quality_issue_count + new Set(scans.map((m) => `${m.row}|${m.column}`).filter((cell) => !failedCells.has(cell))).size;
  const found = foundItems(report, scans);
  const missing = profile.columns
    .filter((c) => c.missing_count > 0)
    .sort((a, b) => b.missing_count - a.missing_count)
    .map((c) => ({ label: c.name, value: c.missing_count, hint: `${c.name}: ${c.missing_count} empty of ${profile.row_count}` }));
  // A value flagged by both methods counts once.
  const unusual = new Map<string, Set<number>>();
  for (const result of report.anomalies) {
    for (const flag of result.flags) {
      if (!flag.column) continue;
      unusual.set(flag.column, (unusual.get(flag.column) ?? new Set()).add(flag.row_number));
    }
  }
  const unusualItems = [...unusual.entries()]
    .map(([label, rows]) => ({ label, value: rows.size }))
    .sort((a, b) => b.value - a.value);

  return (
    <PageBody>
      <div className="flex flex-col gap-6">
        {outdated && (
          <Notice tone="warn">
            <span className="flex flex-wrap items-center justify-between gap-3">
              This report is for version {latest.version_number}; the data is now at version {dataset.current_version}.
              {active && (
                <button type="button" className={`${ui.secondary} ${ui.small}`} disabled={checking} onClick={() => void runChecks()}>
                  {checking ? "Running…" : `Check version ${dataset.current_version}`}
                </button>
              )}
            </span>
          </Notice>
        )}

        <section className={`${ui.panel} flex flex-wrap items-center justify-between gap-5 p-5 sm:p-6`}>
          <div className="max-w-2xl">
            <h2 className={`text-xl font-semibold tracking-tight ${problems ? "text-ink" : "text-pass"}`}>
              {problems
                ? `${plural(problems, "problem")} found in this file`
                : scanning
                  ? "Looking for problems…"
                  : "No problems found in this file"}
            </h2>
            <p className="mt-1 text-[15px] text-ink-2">
              {problems
                ? "Each one is marked on the map below. Review the suggested fixes and approve the ones you agree with."
                : summary.anomaly_flag_count
                  ? "Every check passed. A few numbers are unusual, so take a look at them before you use the data."
                  : "Every check passed. The data is ready to download."}
            </p>
          </div>
          {active && (
            <div className="flex flex-wrap gap-2">
              <Link href={problems ? `${base}/clean` : `${base}/data`} className={`${ui.primary} px-4 py-2.5`}>
                {problems ? "Review suggested fixes" : "Get the data"}
              </Link>
              <Link href={problems ? `${base}/data` : `${base}/clean`} className={`${ui.secondary} px-4 py-2.5`}>
                {problems ? "Look at the rows" : "Clean further"}
              </Link>
            </div>
          )}
        </section>

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat
            label="Values failing a check"
            value={summary.quality_issue_count.toLocaleString()}
            note={`${passed} of ${plural(evaluated, "check")} passed`}
            tone={summary.quality_issue_count ? "fail" : "pass"}
            href={`${base}/quality`}
          />
          <Stat
            label="Formatting problems"
            value={formatting.toLocaleString()}
            note="spaces, spellings, date styles"
            tone={formatting ? "fail" : "pass"}
            href={active ? `${base}/clean` : undefined}
          />
          <Stat
            label="Unusual values"
            value={summary.anomaly_flag_count.toLocaleString()}
            note="to review, not always wrong"
            tone={summary.anomaly_flag_count ? "warn" : "neutral"}
            href={`${base}/anomalies`}
          />
          <Stat
            label="Empty cells"
            value={profile.missing_cell_count.toLocaleString()}
            note={`${Math.round(profile.missing_cell_ratio * 1000) / 10}% of all cells`}
            href={`${base}/data`}
          />
        </div>

        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
          <section className={`${ui.panel} p-5`}>
            <h2 className="mb-4 text-lg font-semibold">Where the problems are</h2>
            <CellMap columns={report.dataset.columns} rowCount={report.dataset.row_count} marks={[...marksFromReport(report), ...scans]} />
          </section>

          <aside className="flex flex-col gap-6">
            {found.length > 0 && (
              <section className={`${ui.panel} p-5`}>
                <h2 className="text-lg font-semibold">What needs fixing</h2>
                <ul className="mt-2 divide-y divide-line text-sm">
                  {found.slice(0, FOUND_SHOWN).map((item) => (
                    <li key={item.text} className="flex gap-2.5 py-2.5">
                      <span aria-hidden className="mt-[7px] h-2 w-2 shrink-0 rounded-full bg-fail" />
                      <span className="min-w-0">
                        <span className="block break-words text-ink">{item.text}</span>
                        <span className="tabular text-[13px] text-muted">{rowList(item.rows)}</span>
                      </span>
                    </li>
                  ))}
                </ul>
                {found.length > FOUND_SHOWN && (
                  <Link href={`${base}/quality`} className={`${ui.link} mt-1 inline-block text-sm`}>
                    and {found.length - FOUND_SHOWN} more
                  </Link>
                )}
              </section>
            )}
            {active && <AskBox datasetId={dataset.id} />}
          </aside>
        </div>

        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 xl:grid-cols-3">
          <section className={`${ui.panel} flex flex-col gap-4 p-5`}>
            <h2 className="text-lg font-semibold">Checks by kind</h2>
            <CheckBars checks={report.quality_checks} />
          </section>
          <section className={`${ui.panel} flex flex-col gap-4 p-5`}>
            <h2 className="text-lg font-semibold">Empty cells per column</h2>
            <BarList items={missing} max={profile.row_count} empty="No column has empty cells." />
          </section>
          <section className={`${ui.panel} flex flex-col gap-4 p-5`}>
            <h2 className="text-lg font-semibold">Unusual values per column</h2>
            <BarList items={unusualItems} tone="warn" empty="No unusual numbers were found." />
          </section>
        </div>
      </div>
    </PageBody>
  );
}

const FOUND_SHOWN = 6;
const NO_MARKS: CellMark[] = [];

/** One line per failed check or scan finding, with its rows. */
function foundItems(report: AnalysisReport, scans: CellMark[]): { text: string; rows: number[] }[] {
  const rows = new Map<string, Set<number>>();
  for (const mark of [...marksFromReport(report).filter((m) => m.kind === "fail"), ...scans]) {
    rows.set(mark.text, (rows.get(mark.text) ?? new Set()).add(mark.row));
  }
  return [...rows.entries()].map(([text, set]) => ({ text, rows: [...set].sort((a, b) => a - b) }));
}

function rowList(rows: number[]): string {
  const shown = rows.slice(0, 5).join(", ");
  return `${rows.length === 1 ? "row" : "rows"} ${shown}${rows.length > 5 ? " …" : ""}`;
}

/**
 * Problems found by scanning the data rather than by a rule (spaces, spellings, date formats,
 * empty rows) come with the suggestions; mark them on the map too. Only for the current version.
 */
function useScanMarks(): { marks: CellMark[]; scanning: boolean } {
  const { dataset } = useDataset();
  const [marks, setMarks] = useState<CellMark[]>([]);
  const [scanning, setScanning] = useState(dataset.status === "active");
  const checked = dataset.analyses[0]?.version_number === dataset.current_version;

  useEffect(() => {
    if (dataset.status !== "active" || !checked) return;
    let cancelled = false;
    generateRecommendations(dataset.id)
      .then(({ data }) => {
        if (cancelled) return;
        const next: CellMark[] = [];
        for (const rec of data.items) {
          if (rec.finding.kind !== "data_scan" || rec.decision !== "pending") continue;
          const columns = rec.finding.columns.length ? rec.finding.columns : [null];
          for (const row of rec.finding.rows) for (const column of columns) next.push({ row, column, kind: "fail", text: rec.title });
        }
        setMarks(next);
      })
      .catch(() => undefined) // the map still shows the checks' findings
      .finally(() => !cancelled && setScanning(false));
    return () => {
      cancelled = true;
    };
  }, [dataset.id, dataset.status, dataset.current_version, checked]);

  return { marks: checked ? marks : NO_MARKS, scanning: checked && scanning };
}
