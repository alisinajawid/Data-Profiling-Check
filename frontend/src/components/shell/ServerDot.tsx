"use client";

import { useEffect, useState } from "react";

import { getHealth } from "@/lib/api";

/** A small "server reachable" indicator; re-checks every minute. */
export default function ServerDot() {
  const [state, setState] = useState<"checking" | "ok" | "down">("checking");

  useEffect(() => {
    let cancelled = false;
    const check = () =>
      getHealth()
        .then(() => !cancelled && setState("ok"))
        .catch(() => !cancelled && setState("down"));
    void check();
    const timer = setInterval(check, 60_000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  const color = state === "ok" ? "bg-pass" : state === "down" ? "bg-fail" : "bg-faint";
  const text = state === "ok" ? "Server connected" : state === "down" ? "Server not reachable" : "Checking server…";
  return (
    <span className="inline-flex items-center gap-2 text-xs text-muted" role="status">
      <span className={`h-2 w-2 rounded-full ${color}`} aria-hidden />
      {text}
    </span>
  );
}
