import { Suspense } from "react";

import AppShell from "@/components/shell/AppShell";

/** The signed-in app. The shell reads the URL, which only exists in the browser, so it streams in. */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<p className="p-8 text-sm text-muted">Loading…</p>}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
