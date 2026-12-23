"use client";

import type { Session } from "@supabase/supabase-js";
import { useEffect, useState } from "react";

import { supabase } from "./supabase";

/**
 * The signed-in session. `undefined` while checking, `null` when signed out.
 * Dev mode (no Supabase keys) has no sign-in: `devMode` is true and the backend uses its dev user.
 */
export function useSession(): { session: Session | null | undefined; devMode: boolean } {
  const [session, setSession] = useState<Session | null | undefined>(supabase ? undefined : null);

  useEffect(() => {
    if (!supabase) return;
    void supabase.auth.getSession().then(({ data }) => setSession(data.session));
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);

  return { session, devMode: supabase === null };
}

export async function signOut(): Promise<void> {
  await supabase?.auth.signOut();
}
