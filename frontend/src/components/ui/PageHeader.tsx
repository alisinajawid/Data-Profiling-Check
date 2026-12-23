/** Title row at the top of a page: what this page is, and its main actions on the right. */
export default function PageHeader({
  title,
  description,
  actions,
  children,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="border-b border-line bg-surface px-5 pt-7 pb-5 sm:px-6 lg:px-10">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight text-ink">{title}</h1>
          {description && <div className="mt-1 text-sm text-muted">{description}</div>}
        </div>
        {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </header>
  );
}

export function PageBody({ children, wide = false }: { children: React.ReactNode; wide?: boolean }) {
  return <div className={`px-5 py-7 sm:px-6 lg:px-10 ${wide ? "max-w-[1440px]" : "max-w-[1200px]"}`}>{children}</div>;
}

export function Notice({
  tone = "neutral",
  children,
}: {
  tone?: "neutral" | "fail" | "warn" | "pass";
  children: React.ReactNode;
}) {
  const styles = {
    neutral: "border-line bg-canvas text-ink-2",
    fail: "border-fail/25 bg-fail-soft text-fail",
    warn: "border-warn/25 bg-warn-soft text-warn",
    pass: "border-pass/25 bg-pass-soft text-pass",
  }[tone];
  return <div className={`rounded-md border px-3.5 py-2.5 text-sm ${styles}`}>{children}</div>;
}

export function Section({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-ink">{title}</h2>
          {description && <p className="mt-0.5 text-sm text-muted">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}
