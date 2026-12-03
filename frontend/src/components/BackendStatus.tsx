"use client";

import { useCallback, useEffect, useState } from "react";

import { API_BASE_URL, ApiError, getHealth, type HealthResponse } from "@/lib/api";

type State =
  | { kind: "loading" }
  | { kind: "ok"; data: HealthResponse; requestId: string | null; checkedAt: Date }
  | { kind: "error"; message: string; code?: string; requestId?: string | null };

export default function BackendStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });

  const check = useCallback(async (signal?: AbortSignal) => {
    setState({ kind: "loading" });
    try {
      const { data, requestId } = await getHealth(signal);
      setState({ kind: "ok", data, requestId, checkedAt: new Date() });
    } catch (error) {
      if (signal?.aborted) return;
      if (error instanceof ApiError) {
        setState({
          kind: "error",
          message: error.message,
          code: error.code,
          requestId: error.requestId,
        });
      } else {
        setState({ kind: "error", message: "Unknown error" });
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch on mount
    void check(controller.signal);
    return () => controller.abort();
  }, [check]);

  const dot =
    state.kind === "ok"
      ? "bg-emerald-500"
      : state.kind === "error"
        ? "bg-red-500"
        : "bg-amber-400 animate-pulse";

  return (
    <section
      aria-live="polite"
      className="rounded-lg border border-zinc-200 p-5 dark:border-zinc-800"
    >
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className={`h-3 w-3 rounded-full ${dot}`} aria-hidden />
          <h2 className="font-medium text-zinc-900 dark:text-zinc-50">
            Backend status
          </h2>
        </div>
        <button
          type="button"
          onClick={() => void check()}
          disabled={state.kind === "loading"}
          className="rounded-md border border-zinc-300 px-3 py-1 text-sm text-zinc-700 hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-900"
        >
          Check again
        </button>
      </div>

      <div className="mt-3 text-sm text-zinc-600 dark:text-zinc-400">
        {state.kind === "loading" && <p>Checking {API_BASE_URL}/health …</p>}

        {state.kind === "ok" && (
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1">
            <dt>Status</dt>
            <dd className="font-medium text-emerald-600">{state.data.status}</dd>
            <dt>Service</dt>
            <dd>{state.data.service}</dd>
            <dt>Version</dt>
            <dd>{state.data.version}</dd>
            <dt>Environment</dt>
            <dd>{state.data.environment}</dd>
            <dt>Checked</dt>
            <dd>{state.checkedAt.toLocaleTimeString()}</dd>
            {state.requestId && (
              <>
                <dt>Request ID</dt>
                <dd className="font-mono text-xs leading-5">{state.requestId}</dd>
              </>
            )}
          </dl>
        )}

        {state.kind === "error" && (
          <div className="flex flex-col gap-1">
            <p className="text-red-600">{state.message}</p>
            {(state.code || state.requestId) && (
              <p className="font-mono text-xs">
                {state.code}
                {state.requestId && ` · request ${state.requestId}`}
              </p>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
