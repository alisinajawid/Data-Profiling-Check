"use client";

import { useEffect, useState } from "react";

import PageHeader, { Notice, PageBody, Section } from "@/components/ui/PageHeader";
import { ApiError, getAIStatus, pingAI } from "@/lib/api";
import type { AIStatus, PingResult } from "@/lib/types";
import { ui } from "@/lib/ui";

const STATE: Record<string, { text: string; cls: string }> = {
  ready: { text: "Ready", cls: "bg-pass-soft text-pass" },
  resting: { text: "Resting", cls: "bg-warn-soft text-warn" },
  missing_key: { text: "No key", cls: "bg-canvas text-muted ring-1 ring-line" },
};

export default function AIPage() {
  const [status, setStatus] = useState<AIStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ping, setPing] = useState<{ result?: PingResult; error?: string; running: boolean }>({ running: false });

  async function load() {
    try {
      setStatus((await getAIStatus()).data);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the AI status.");
    }
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- load on open
    void load();
  }, []);

  async function test() {
    setPing({ running: true });
    try {
      setPing({ running: false, result: (await pingAI()).data });
    } catch (err) {
      setPing({ running: false, error: err instanceof ApiError ? err.message : "The test failed." });
    }
    void load();
  }

  return (
    <>
      <PageHeader
        title="AI providers"
        description="The models that will write suggestions. Only summaries and masked examples are ever sent to them."
        actions={
          <button type="button" className={ui.secondary} disabled={!status?.enabled || ping.running} onClick={() => void test()}>
            {ping.running ? "Testing…" : "Send a test message"}
          </button>
        }
      />
      <PageBody>
        <div className="flex flex-col gap-8">
          {error && <Notice tone="fail">{error}</Notice>}
          {ping.result && (
            <Notice tone="pass">
              {ping.result.provider} ({ping.result.model}) answered in {ping.result.latency_ms} ms
              {ping.result.fallback_used && `, after ${ping.result.failures.map((f) => `${f.provider} failed (${f.kind})`).join(", ")}`}.
            </Notice>
          )}
          {ping.error && <Notice tone="fail">{ping.error}</Notice>}

          {status && !status.enabled && (
            <Notice tone="warn">
              AI is off: no provider has a key. Everything else works. Add keys to <span className="font-mono">backend/.env</span> (see
              the README, “AI providers”).
            </Notice>
          )}

          {status && (
            <Section title="Providers, in order of preference" description="If one fails, the next one answers.">
              {status.providers.length === 0 ? (
                <p className="text-sm text-muted">
                  None configured. Set <span className="font-mono">LLM_CHAIN</span> in backend/.env.
                </p>
              ) : (
                <ol className={`${ui.panel} divide-y divide-line`}>
                  {status.providers.map((p, index) => (
                    <li key={p.name} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
                      <span className="tabular w-5 text-muted">{index + 1}</span>
                      <span className="font-medium text-ink">{p.name}</span>
                      <span className="font-mono text-xs text-muted">{p.model}</span>
                      <span className={`ml-auto rounded px-1.5 py-0.5 text-xs font-medium ${STATE[p.state].cls}`}>{STATE[p.state].text}</span>
                      {p.detail && <span className="w-full pl-8 text-xs text-muted">{p.detail}</span>}
                    </li>
                  ))}
                </ol>
              )}
            </Section>
          )}

          {status && (
            <Section title="Your use in the last 24 hours">
              <dl className={`${ui.panel} grid grid-cols-3 divide-x divide-line text-sm`}>
                {[
                  ["Calls", status.usage.calls_24h],
                  ["Failed", status.usage.errors_24h],
                  ["Answered by a backup", status.usage.fallbacks_24h],
                ].map(([label, value]) => (
                  <div key={label} className="px-4 py-3">
                    <dt className="text-xs text-muted">{label}</dt>
                    <dd className="tabular mt-0.5 text-lg font-semibold text-ink">{value}</dd>
                  </div>
                ))}
              </dl>
            </Section>
          )}
        </div>
      </PageBody>
    </>
  );
}
