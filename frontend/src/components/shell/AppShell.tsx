"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import Logo from "./Logo";
import Sidebar from "./Sidebar";
import { useSession } from "@/lib/session";

/** The signed-in app: a sidebar and the page. Signed-out visitors go to the sign-in page. */
export default function AppShell({ children }: { children: React.ReactNode }) {
  const { session, devMode } = useSession();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    if (session === null && !devMode) router.replace("/sign-in");
  }, [session, devMode, router]);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: KeyboardEvent) => event.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [menuOpen]);

  if (!devMode && !session) {
    return <p className="p-8 text-sm text-muted">{session === undefined ? "Checking your session…" : "Opening sign-in…"}</p>;
  }

  const email = session?.user.email;
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_1fr]">
      <aside className="sticky top-0 hidden h-screen border-r border-line bg-canvas lg:block">
        <Sidebar email={email} devMode={devMode} />
      </aside>

      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-line bg-surface px-4 py-3 lg:hidden">
        <Logo href="/app" />
        <button
          type="button"
          onClick={() => setMenuOpen(true)}
          className="rounded-md border border-line-strong px-2.5 py-1 text-sm text-ink"
          aria-expanded={menuOpen}
        >
          Menu
        </button>
      </header>
      {menuOpen && (
        <div className="fixed inset-0 z-30 lg:hidden" role="dialog" aria-modal aria-label="Menu">
          <button type="button" aria-label="Close menu" className="absolute inset-0 bg-ink/30" onClick={() => setMenuOpen(false)} />
          <aside className="relative h-full w-64 bg-canvas shadow-xl">
            <button
              type="button"
              onClick={() => setMenuOpen(false)}
              className="absolute top-3 right-3 z-10 rounded-md px-2 py-1 text-sm text-muted hover:bg-line/50 hover:text-ink"
            >
              Close
            </button>
            <Sidebar email={email} devMode={devMode} onNavigate={() => setMenuOpen(false)} />
          </aside>
        </div>
      )}

      <main className="min-w-0 bg-surface lg:min-h-screen">{children}</main>
    </div>
  );
}
