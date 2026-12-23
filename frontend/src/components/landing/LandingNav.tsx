"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { signOut, useSession } from "@/lib/session";
import { ui } from "@/lib/ui";

/** Sign in, or open the app when already signed in. Also finishes the email-link sign-in. */
export default function LandingNav() {
  const { session, devMode } = useSession();
  const router = useRouter();

  useEffect(() => {
    // Coming back from the email link or Google: the session arrives in the URL; go straight to the app.
    if (session && window.location.hash.includes("access_token")) router.replace("/app");
  }, [session, router]);

  if (devMode) {
    return (
      <Link href="/app" className={ui.primary}>
        Open the app
      </Link>
    );
  }
  if (session) {
    return (
      <span className="flex items-center gap-2">
        <button type="button" onClick={() => void signOut()} className={ui.ghost}>
          Sign out
        </button>
        <Link href="/app" className={ui.primary}>
          Open the app
        </Link>
      </span>
    );
  }
  return (
    <span className="flex items-center gap-2">
      <Link href="/sign-in" className={ui.secondary}>
        Log in
      </Link>
      <Link href="/sign-in" className={ui.primary}>
        Get started
      </Link>
    </span>
  );
}
