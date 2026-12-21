import type { Metadata } from "next";

import UploadForm from "@/components/UploadForm";
import PageHeader, { PageBody } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Upload a file" };

const STEPS: [string, string][] = [
  ["Check", "Every cell is profiled and tested against your rules: empty, repeated, out of range, wrong format."],
  ["Review", "See where the problems are, with the row and the reason for each one."],
  ["Clean", "Pick a suggested fix, ask in your own words, or build a step. Each one is previewed first."],
  ["Download", "Approve the changes and download the clean file as CSV or Excel. The original never changes."],
];

export default function UploadPage() {
  return (
    <>
      <PageHeader
        title="Upload a file"
        description="CSV or Excel. A private working copy is kept for 24 hours; the reports stay in your history."
      />
      <PageBody>
        <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-[minmax(0,640px)_minmax(0,1fr)]">
          <UploadForm />
          <aside className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5">
            <h2 className="text-[15px] font-semibold text-ink">What happens next</h2>
            <ol className="flex flex-col gap-3 text-sm">
              {STEPS.map(([title, text], i) => (
                <li key={title} className="flex gap-3">
                  <span className="tabular flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent">
                    {i + 1}
                  </span>
                  <span>
                    <span className="font-medium text-ink">{title}</span>
                    <span className="block text-muted">{text}</span>
                  </span>
                </li>
              ))}
            </ol>
            <p className="border-t border-line pt-3 text-xs text-muted">
              The file itself never goes to an AI provider: only column names, counts and masked examples do.
            </p>
          </aside>
        </div>
      </PageBody>
    </>
  );
}
