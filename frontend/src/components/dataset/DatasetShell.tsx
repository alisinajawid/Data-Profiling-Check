"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { DatasetProvider, useDataset } from "@/components/dataset/DatasetContext";
import PageHeader from "@/components/ui/PageHeader";
import { ApiError, deleteDataset } from "@/lib/api";
import { notifyDatasetsChanged } from "@/lib/events";
import { formatBytes, formatDateTime } from "@/lib/format";
import { plural, ui } from "@/lib/ui";

export default function DatasetShell({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<p className="px-6 py-10 text-sm text-muted lg:px-10">Loading the dataset…</p>}>
      <WithDataset>{children}</WithDataset>
    </Suspense>
  );
}

function WithDataset({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>();
  return (
    <DatasetProvider id={id}>
      <DatasetHeader />
      {children}
    </DatasetProvider>
  );
}

function DatasetHeader() {
  const { dataset, report, reload } = useDataset();
  const pathname = usePathname();
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tabBar = useRef<HTMLElement>(null);

  // On a phone the tabs scroll sideways: keep the open one in sight.
  useEffect(() => {
    const bar = tabBar.current;
    const open = bar?.querySelector('[aria-current="page"]');
    if (!bar || !open) return;
    const [outer, inner] = [bar.getBoundingClientRect(), open.getBoundingClientRect()];
    bar.scrollLeft += inner.left - outer.left - (outer.width - inner.width) / 2;
  }, [pathname]);
  const base = `/app/datasets/${dataset.id}`;
  const version = dataset.versions.find((v) => v.number === dataset.current_version);
  const active = dataset.status === "active";

  const failed = report?.summary.checks_failed ?? 0;
  const flags = report?.summary.anomaly_flag_count ?? 0;
  const tabs = [
    { href: base, label: "Overview" },
    { href: `${base}/quality`, label: "Quality", count: failed, tone: "fail" },
    { href: `${base}/anomalies`, label: "Anomalies", count: flags, tone: "warn" },
    { href: `${base}/clean`, label: "Clean", off: !active },
    { href: `${base}/data`, label: "Data" },
    { href: `${base}/history`, label: "History", count: dataset.current_version - 1, tone: "neutral" },
  ];

  async function remove() {
    try {
      await deleteDataset(dataset.id);
      notifyDatasetsChanged();
      setConfirming(false);
      await reload();
      router.push(base);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the files.");
    }
  }

  return (
    <PageHeader
      title={<span className="font-mono text-[20px] tracking-normal break-all">{dataset.file_name}</span>}
      description={
        <span className="tabular">
          {version && `${version.row_count.toLocaleString()} rows × ${version.column_count} columns`}
          {` · version ${dataset.current_version} · ${dataset.file_format.toUpperCase()}, ${formatBytes(dataset.size_bytes)} · `}
          {active ? (
            <>file kept until {formatDateTime(dataset.expires_at)}</>
          ) : (
            <span className="text-warn">
              file {dataset.status === "expired" ? "expired" : "deleted"}; {plural(dataset.analyses.length, "report")} kept
            </span>
          )}
        </span>
      }
      actions={
        active &&
        (confirming ? (
          <>
            <span className="text-sm text-ink-2">Delete the working copy? Reports stay.</span>
            <button type="button" className={ui.danger} onClick={() => void remove()}>
              Delete files
            </button>
            <button type="button" className={ui.secondary} onClick={() => setConfirming(false)}>
              Keep
            </button>
          </>
        ) : (
          <button type="button" className={`${ui.ghost} max-sm:-ml-3`} onClick={() => setConfirming(true)}>
            Delete file
          </button>
        ))
      }
    >
      {error && <p className="mt-2 text-sm text-fail">{error}</p>}
      <nav ref={tabBar} className="-mb-5 mt-5 flex gap-1 overflow-x-auto" aria-label="Dataset sections">
        {tabs.map((tab) => {
          const on = tab.href === base ? pathname === base : pathname.startsWith(tab.href);
          if (tab.off) {
            return (
              <span
                key={tab.href}
                className="cursor-not-allowed whitespace-nowrap border-b-2 border-transparent px-3 pb-3 text-[15px] text-faint"
                title="The working copy is gone; upload the file again to use this."
              >
                {tab.label}
              </span>
            );
          }
          return (
            <Link
              key={tab.href}
              href={tab.href}
              aria-current={on ? "page" : undefined}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 pb-3 text-[15px] ${
                on ? "border-accent font-medium text-accent" : "border-transparent text-muted hover:text-ink"
              }`}
            >
              {tab.label}
              {!!tab.count && (
                <span
                  className={`tabular rounded-full px-1.5 text-xs leading-5 font-medium ${
                    tab.tone === "fail" ? "bg-fail-soft text-fail" : tab.tone === "warn" ? "bg-warn-soft text-warn" : "bg-canvas text-muted"
                  }`}
                >
                  {tab.count}
                </span>
              )}
            </Link>
          );
        })}
      </nav>
    </PageHeader>
  );
}
