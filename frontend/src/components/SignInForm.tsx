"use client";

import { useState } from "react";

import { supabase } from "@/lib/supabase";
import { ui } from "@/lib/ui";

type State =
  | { kind: "idle" }
  | { kind: "sending" }
  | { kind: "sent" }
  | { kind: "verifying" }
  | { kind: "error"; message: string };

/** No passwords: Google, or an email with a link and a 6-digit code. */
export default function SignInForm() {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });

  // After the email link or Google, the user comes back to the site, which opens the app.
  const returnTo = typeof window === "undefined" ? undefined : window.location.origin;

  async function google() {
    const { error } = await supabase!.auth.signInWithOAuth({ provider: "google", options: { redirectTo: returnTo } });
    if (error) setState({ kind: "error", message: error.message });
  }

  async function sendLink(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setState({ kind: "sending" });
    const { error } = await supabase!.auth.signInWithOtp({
      email: email.trim(),
      options: { emailRedirectTo: returnTo }, // a new account is created on first sign-in
    });
    setState(error ? { kind: "error", message: error.message } : { kind: "sent" });
  }

  /** The 6-digit code from the same email: works on any device, with no redirect. */
  async function verifyCode(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setState({ kind: "verifying" });
    const { error } = await supabase!.auth.verifyOtp({ email: email.trim(), token: code.trim(), type: "email" });
    if (error) setState({ kind: "error", message: error.message });
  }

  const codeStep = state.kind === "sent" || state.kind === "verifying" || (state.kind === "error" && code !== "");

  return (
    <div className="flex flex-col gap-5">
      <button type="button" onClick={() => void google()} className={`${ui.secondary} w-full py-2.5`}>
        <GoogleMark /> Continue with Google
      </button>

      <div className="flex items-center gap-3 text-xs text-faint">
        <span className="h-px flex-1 bg-line" /> or with your email <span className="h-px flex-1 bg-line" />
      </div>

      {codeStep ? (
        <div className="flex flex-col gap-3">
          <p className="rounded-md border border-pass/25 bg-pass-soft px-3.5 py-2.5 text-sm text-pass">
            We sent an email to <strong className="font-semibold">{email}</strong>. Click the link in it, or type the
            6-digit code here.
          </p>
          <form onSubmit={verifyCode} className="flex flex-col gap-3">
            <label className="flex flex-col gap-1.5">
              <span className={ui.label}>Code from the email</span>
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                required
                pattern="[0-9]{6,10}"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                placeholder="123456"
                className={`${ui.input} font-mono tracking-[0.3em]`}
              />
            </label>
            <button type="submit" disabled={state.kind === "verifying"} className={`${ui.primary} w-full py-2.5`}>
              {state.kind === "verifying" ? "Checking…" : "Sign in"}
            </button>
          </form>
          <button
            type="button"
            onClick={() => {
              setCode("");
              setState({ kind: "idle" });
            }}
            className="self-start text-sm text-muted hover:text-ink"
          >
            Use a different email
          </button>
        </div>
      ) : (
        <form onSubmit={sendLink} className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5">
            <span className={ui.label}>Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className={ui.input}
            />
          </label>
          <button type="submit" disabled={state.kind === "sending"} className={`${ui.primary} w-full py-2.5`}>
            {state.kind === "sending" ? "Sending…" : "Email me a sign-in link"}
          </button>
        </form>
      )}

      {state.kind === "error" && <p className="text-sm text-fail">{state.message}</p>}
    </div>
  );
}

function GoogleMark() {
  return (
    <svg width="16" height="16" viewBox="0 0 48 48" aria-hidden>
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}
