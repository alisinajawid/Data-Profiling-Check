"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import Logo from "@/components/shell/Logo";
import SignInForm from "@/components/SignInForm";
import { useSession } from "@/lib/session";
import { ui } from "@/lib/ui";

export default function SignInPage() {
  const { session, devMode } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (session) router.replace("/app");
  }, [session, router]);

  return (
    <div className="flex min-h-screen flex-col bg-canvas">
      <header className="px-6 py-5 lg:px-10">
        <Logo />
      </header>
      <main className="flex flex-1 items-start justify-center px-6 pt-10 pb-20 sm:pt-20">
        <div className="w-full max-w-[380px]">
          <h1 className="text-[22px] font-semibold tracking-tight text-ink">Sign in</h1>
          <p className="mt-1 mb-7 text-sm text-muted">
            No password. New here? Signing in creates your account. Your files and reports are private to you.
          </p>
          <div className="rounded-lg border border-line bg-surface p-6">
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
        </div>
      </main>
    </div>
  );
}
