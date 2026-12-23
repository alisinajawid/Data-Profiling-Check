/**
 * Supabase client for sign-in (A1). Null when the keys are not set: the app then
 * runs in dev mode with no sign-in (the backend must also run with AUTH_MODE=dev).
 */
import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
// Supabase → Project Settings → API keys: the publishable (anon) key. Safe in the browser.
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

export const supabase: SupabaseClient | null =
  url && key
    ? createClient(url, key, {
        auth: {
          persistSession: true, // stay signed in across visits
          autoRefreshToken: true, // renew the access token before it expires
          detectSessionInUrl: true, // pick up the session after the email link or Google redirect
          flowType: "implicit", // the email link works even if opened in another browser
        },
      })
    : null;
