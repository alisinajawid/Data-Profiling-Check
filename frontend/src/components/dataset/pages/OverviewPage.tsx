"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import BarList from "@/components/charts/BarList";
import CellMap, { type CellMark, marksFromReport } from "@/components/charts/CellMap";
import CheckBars from "@/components/charts/CheckBars";
import AskBox from "@/components/AskBox";
import { useDataset } from "@/components/dataset/DatasetContext";
import { Notice, PageBody } from "@/components/ui/PageHeader";
import { generateRecommendations } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { plural, ui } from "@/lib/ui";

export default function OverviewPage() {
  const { dataset, report, runChecks, checking } = useDataset();
  const base = `/app/datasets/${dataset.id}`;
  const active = dataset.status === "active";
  const scans = useScanMarks();

  if (!report) {
    return (
      <PageBody>
        <div className={`${ui.panel} flex flex-col items-start gap-3 p-6`}>
          <h2 className="text-[15px] font-semibold">The checks have not run yet</h2>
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

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
          <section className={`${ui.panel} p-5`}>
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-[15px] font-semibold">Where the problems are</h2>
              <span className="text-xs text-muted">Hover a cell for the rows and the reason</span>
            </div>
            <CellMap columns={report.dataset.columns} rowCount={report.dataset.row_count} marks={[...marksFromReport(report), ...scans]} />
          </section>

          <aside className="flex flex-col gap-4">
            <dl className={`${ui.panel} divide-y divide-line text-sm`}>
              <Fact label="Checks passed" value={`${passed} of ${evaluated}`} tone={passed < evaluated ? "fail" : "pass"} />
              <Fact label="Values failing a check" value={summary.quality_issue_count.toLocaleString()} tone={summary.quality_issue_count ? "fail" : "pass"} />
              {scans.length > 0 && (
                <Fact
                  label="Formatting problems"
                  value={new Set(scans.map((m) => `${m.row}|${m.column}`)).size.toLocaleString()}
                  tone="fail"
                />
              )}
              <Fact label="Unusual values" value={summary.anomaly_flag_count.toLocaleString()} tone={summary.anomaly_flag_count ? "warn" : undefined} />
              <Fact
                label="Empty cells"
                value={`${profile.missing_cell_count.toLocaleString()} (${Math.round(profile.missing_cell_ratio * 1000) / 10}%)`}
              />
              <Fact label="Checked" value={formatDateTime(report.created_at)} />
            </dl>
            {active && summary.quality_issue_count + summary.anomaly_flag_count > 0 && (
              <Link href={`${base}/clean`} className={ui.primary}>
                Review suggested fixes
              </Link>
            )}
            <div className="flex flex-col gap-1 text-sm">
              <Link className={ui.link} href={`${base}/quality`}>
                See all {plural(report.quality_checks.length, "check")}
              </Link>
              {active && (
                <Link className={ui.link} href={`${base}/data`}>
                  Look at the rows
                </Link>
              )}
            </div>
            {active && <AskBox datasetId={dataset.id} />}
          </aside>
        </div>

        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 xl:grid-cols-3">
          <section className={`${ui.panel} flex flex-col gap-4 p-5`}>
            <h2 className="text-[15px] font-semibold">Checks by kind</h2>
            <CheckBars checks={report.quality_checks} />
          </section>
          <section className={`${ui.panel} flex flex-col gap-4 p-5`}>
            <h2 className="text-[15px] font-semibold">Empty cells per column</h2>
            <BarList items={missing} max={profile.row_count} empty="No column has empty cells." />
          </section>
          <section className={`${ui.panel} flex flex-col gap-4 p-5`}>
            <h2 className="text-[15px] font-semibold">Unusual values per column</h2>
            <BarList items={unusualItems} tone="warn" empty="No unusual numbers were found." />
          </section>
        </div>
      </div>
    </PageBody>
  );
}

function Fact({ label, value, tone }: { label: string; value: string; tone?: "fail" | "pass" | "warn" }) {
  const color = tone === "fail" ? "text-fail" : tone === "pass" ? "text-pass" : tone === "warn" ? "text-warn" : "text-ink";
  return (
    <div className="flex items-baseline justify-between gap-3 px-4 py-2.5">
      <dt className="text-muted">{label}</dt>
      <dd className={`tabular font-medium ${color}`}>{value}</dd>
    </div>
  );
}

/**
 * Problems found by scanning the data rather than by a rule (spaces, spellings, date formats,
 * empty rows) come with the suggestions; mark them on the map too. Only for the current version.
 */
function useScanMarks(): CellMark[] {
  const { dataset } = useDataset();
  const [marks, setMarks] = useState<CellMark[]>([]);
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
      .catch(() => undefined); // the map still shows the checks' findings
    return () => {
      cancelled = true;
    };
  }, [dataset.id, dataset.status, dataset.current_version, checked]);

  return checked ? marks : [];
}
