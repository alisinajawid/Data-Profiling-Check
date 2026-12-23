import Link from "next/link";

import CellMap, { type CellMark } from "@/components/charts/CellMap";
import LandingNav from "@/components/landing/LandingNav";
import Logo from "@/components/shell/Logo";
import StatusBadge from "@/components/ui/StatusBadge";
import { PRODUCT } from "@/lib/brand";
import { ui } from "@/lib/ui";

/** An invented 42-row customer list, to show what the map looks like. Labelled as an example. */
const EXAMPLE_COLUMNS = ["customer_id", "name", "city", "signup_date", "amount"];
const EXAMPLE_MARKS: CellMark[] = [
  ...[3, 9, 15, 27, 31, 38].map((row) => ({ row, column: "name", kind: "fail" as const, text: "extra spaces" })),
  ...[5, 12, 22, 29].map((row) => ({ row, column: "city", kind: "fail" as const, text: "spelled two ways" })),
  ...[7, 8, 19, 24, 36].map((row) => ({ row, column: "signup_date", kind: "fail" as const, text: "another date format" })),
  { row: 18, column: null, kind: "fail", text: "empty row" },
  { row: 34, column: null, kind: "fail", text: "empty row" },
  { row: 11, column: "amount", kind: "fail", text: "'12,5' is not a number" },
  { row: 26, column: "amount", kind: "fail", text: "'abc' is not a number" },
  { row: 40, column: "amount", kind: "anomaly", text: "unusual value 98000" },
];

const STEPS = [
  {
    title: "Upload a CSV or Excel file",
    body: "Up to 10 MB. You get a private working copy; nothing is shared.",
  },
  {
    title: "See where the problems are",
    body: "Every column is profiled and checked. Each problem points to its row, its value and the reason.",
  },
  {
    title: "Approve fixes one at a time",
    body: "Each suggested fix explains itself and its risks. You see a preview first, and every step makes a new version.",
  },
  {
    title: "Download the clean file",
    body: "Take it as Excel or CSV. Save your steps and use them again on next month's file.",
  },
];

const CHECKS = [
  { name: "Completeness", example: "A required cell is empty, or a whole row is blank." },
  { name: "Uniqueness", example: "The same customer ID appears twice, or a row is repeated." },
  { name: "Validity", example: "“abc” in a number column, a date that does not exist, a quantity above its limit." },
  { name: "Consistency", example: "A line total that is not quantity × price; a city spelled two ways." },
];

export default function LandingPage() {
  return (
    <div className="bg-surface">
      <header className="mx-auto flex max-w-[1160px] items-center justify-between px-6 py-5">
        <Logo />
        <nav className="flex items-center gap-6">
          <span className="hidden items-center gap-6 text-sm text-ink-2 sm:flex">
            <a href="#how" className="hover:text-ink">
              How it works
            </a>
            <a href="#checks" className="hover:text-ink">
              What it checks
            </a>
          </span>
          <LandingNav />
        </nav>
      </header>

      <main>
        <section className="mx-auto grid max-w-[1160px] grid-cols-1 items-center gap-12 px-6 pt-12 pb-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:pt-20">
          <div className="flex flex-col gap-6">
            <h1 className="max-w-[16ch] text-[40px] leading-[1.08] font-semibold tracking-[-0.02em] text-ink sm:text-[52px]">
              Find what&apos;s wrong with your spreadsheet.
            </h1>
            <p className="max-w-[46ch] text-lg leading-relaxed text-ink-2">
              {PRODUCT.name} checks every cell of a CSV or Excel file, shows you exactly where the problems are, and
              suggests fixes you approve one step at a time. No code, no formulas.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Link href="/sign-in" className={`${ui.primary} px-5 py-2.5 text-[15px]`}>
                Check a file
              </Link>
              <a href="#how" className={`${ui.secondary} px-5 py-2.5 text-[15px]`}>
                See how it works
              </a>
            </div>
          </div>

          <div className="rounded-xl border border-line bg-canvas p-3 sm:p-4" aria-label="Example of the problem map">
            <div className="rounded-lg border border-line bg-surface p-4 sm:p-5">
              <div className="mb-4 flex items-baseline justify-between gap-3">
                <span className="font-mono text-sm font-medium text-ink">customers.csv</span>
                <span className="text-xs text-muted">Example · 42 rows</span>
              </div>
              <CellMap columns={EXAMPLE_COLUMNS} rowCount={42} marks={EXAMPLE_MARKS} caption="Invented example data" compact />
            </div>
            <div className="mt-3 flex flex-col gap-2 rounded-lg border border-line bg-surface p-4" aria-hidden>
              <div className="flex items-center gap-2">
                <StatusBadge status="fix" />
                <span className="text-sm font-medium text-ink">Trim spaces in 6 names</span>
              </div>
              <p className="text-sm text-ink-2">
                “ Aigul  ” and “Aigul” are counted as two people. Removing the spaces at the start and end changes no
                letters.
              </p>
              <div className="flex gap-2">
                <span className={`${ui.primary} ${ui.small}`}>Preview this fix</span>
                <span className={`${ui.secondary} ${ui.small}`}>Dismiss</span>
              </div>
            </div>
          </div>
        </section>

        <section id="how" className="border-t border-line bg-canvas">
          <div className="mx-auto max-w-[1160px] px-6 py-20">
            <h2 className="text-[28px] font-semibold tracking-tight text-ink">How it works</h2>
            <ol className="mt-10 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((step, index) => (
                <li key={step.title} className={`${ui.panel} flex flex-col gap-2 p-6`}>
                  <span className="tabular flex h-8 w-8 items-center justify-center rounded-full bg-accent text-sm font-semibold text-white">
                    {index + 1}
                  </span>
                  <h3 className="mt-2 text-[17px] font-semibold text-ink">{step.title}</h3>
                  <p className="max-w-[38ch] text-[15px] leading-relaxed text-ink-2">{step.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="checks" className="border-t border-line">
          <div className="mx-auto grid max-w-[1160px] grid-cols-1 gap-12 px-6 py-20 lg:grid-cols-[320px_1fr]">
            <div>
              <h2 className="text-[28px] font-semibold tracking-tight text-ink">What it checks</h2>
              <p className="mt-3 text-[15px] leading-relaxed text-ink-2">
                Four kinds of check, plus a scan for numbers that are far from the rest of their column. Unusual is not
                the same as wrong, so those are shown for you to review, never changed on their own.
              </p>
            </div>
            <dl className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2">
              {CHECKS.map((check) => (
                <div key={check.name} className="bg-surface p-6">
                  <dt className="text-[15px] font-semibold text-ink">{check.name}</dt>
                  <dd className="mt-1.5 text-[15px] leading-relaxed text-ink-2">{check.example}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section className="border-t border-line bg-canvas">
          <div className="mx-auto grid max-w-[1160px] grid-cols-1 gap-8 px-6 py-16 md:grid-cols-3">
            <p className="text-[15px] leading-relaxed text-ink-2">
              <strong className="block font-semibold text-ink">Your original stays as it was.</strong>
              Every fix makes a new version, and you can look at the rows of any version.
            </p>
            <p className="text-[15px] leading-relaxed text-ink-2">
              <strong className="block font-semibold text-ink">Files are deleted after 24 hours.</strong>
              The reports stay in your history; the data itself does not.
            </p>
            <p className="text-[15px] leading-relaxed text-ink-2">
              <strong className="block font-semibold text-ink">AI sees summaries, not your file.</strong>
              When AI helps, it gets column summaries and masked examples only.
            </p>
          </div>
        </section>

        <section className="border-t border-line">
          <div className="mx-auto flex max-w-[1160px] flex-wrap items-center justify-between gap-6 px-6 py-16">
            <h2 className="text-[28px] font-semibold tracking-tight text-ink">See what&apos;s wrong with your file.</h2>
            <Link href="/sign-in" className={`${ui.primary} px-5 py-2.5 text-[15px]`}>
              Check a file
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-[1160px] flex-wrap items-center justify-between gap-4 px-6 py-8 text-sm text-muted">
          <Logo />
          <span>A senior thesis project in Software Engineering at AUCA.</span>
        </div>
      </footer>
    </div>
  );
}
