"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import Logo, { LogoMark } from "@/components/shell/Logo";
import SignInForm from "@/components/SignInForm";
import { PRODUCT } from "@/lib/brand";
import { useSession } from "@/lib/session";
import { ui } from "@/lib/ui";

const POINTS: [string, string][] = [
  ["See every problem", "Empty, repeated, out-of-range and badly formatted cells, each with its row and reason."],
  ["Approve every change", "Suggested fixes are previewed first. Nothing changes until you say so."],
  ["Keep the original", "Each step makes a new version; your upload is never touched."],
];

// A small picture of a checked table: 1 = failed a check, 2 = unusual value.
const GRID = [
  [0, 0, 1, 0, 0],
  [0, 0, 0, 0, 0],
  [1, 0, 0, 0, 0],
  [0, 0, 0, 2, 0],
  [0, 1, 0, 0, 0],
  [0, 0, 0, 0, 1],
  [0, 0, 0, 0, 0],
];

export default function SignInPage() {
  const { session, devMode } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (session) router.replace("/app");
  }, [session, router]);

  return (
    <div className="grid min-h-screen grid-cols-1 bg-canvas lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-ink px-10 py-9 text-white lg:flex">
        <Link href="/" className="inline-flex w-fit items-center gap-2 text-[15px] font-semibold tracking-tight text-white">
          <LogoMark />
          {PRODUCT.name}
        </Link>

        <div className="flex max-w-md flex-col gap-8">
          <div>
            <h2 className="text-[28px] leading-tight font-semibold tracking-tight">
              Find what&apos;s wrong with your spreadsheet, then fix it safely.
            </h2>
            <p className="mt-3 text-sm text-white/70">CSV and Excel files. No code, no formulas.</p>
          </div>

          <div className="rounded-lg border border-white/10 bg-white/5 p-4" aria-hidden>
            <div className="grid grid-cols-5 gap-1.5">
              {GRID.flat().map((cell, i) => (
                <span
                  key={i}
                  className={`h-3 rounded-sm ${cell === 1 ? "bg-[#e0574b]" : cell === 2 ? "bg-[#d08a2c]" : "bg-white/12"}`}
                />
              ))}
            </div>
            <div className="mt-3 flex gap-4 text-[11px] text-white/60">
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[#e0574b]" /> Failed a check
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[#d08a2c]" /> Unusual value
              </span>
            </div>
          </div>

          <ul className="flex flex-col gap-4">
            {POINTS.map(([title, text]) => (
              <li key={title} className="flex gap-3">
                <svg className="mt-0.5 h-4 w-4 shrink-0 text-[#7ea6f5]" viewBox="0 0 16 16" fill="none" aria-hidden>
                  <path d="M3 8.5 6.5 12 13 4.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span className="text-sm">
                  <span className="font-medium">{title}</span>
                  <span className="block text-white/65">{text}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>

        <p className="text-xs text-white/50">Your files and reports are private to you. AI sees masked summaries, never the file.</p>
      </aside>

      <main className="flex flex-col px-6 py-6 sm:px-10">
        <header className="flex items-center justify-between lg:justify-end">
          <span className="lg:hidden">
            <Logo />
          </span>
          <Link href="/" className="text-sm text-muted hover:text-ink">
            ← Back to home
          </Link>
        </header>

        <div className="flex flex-1 items-center justify-center py-12">
          <div className="w-full max-w-[400px]">
            <h1 className="text-[26px] font-semibold tracking-tight text-ink">Welcome to {PRODUCT.name}</h1>
            <p className="mt-1.5 mb-7 text-sm text-muted">
              Sign in or create an account. There is no password to remember.
            </p>
            <div className="rounded-xl border border-line bg-surface p-6 shadow-[0_1px_2px_rgba(20,23,31,0.04),0_8px_24px_-12px_rgba(20,23,31,0.12)]">
              {devMode ? (
                <div className="flex flex-col gap-4">
                  <p className="text-sm text-ink-2">
                    Sign-in is off in dev mode (no Supabase keys in <span className="font-mono">frontend/.env.local</span>).
                    Everything you upload belongs to one local user.
                  </p>
                  <Link href="/app" className={`${ui.primary} w-full py-2.5`}>
                    Open the app
                  </Link>
                </div>
              ) : session === undefined ? (
                <p className="text-sm text-muted">Checking…</p>
              ) : (
                <SignInForm />
              )}
            </div>
            <p className="mt-5 text-center text-xs text-faint">
              New here? Signing in creates your account. Working copies of files are deleted after 24 hours.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
