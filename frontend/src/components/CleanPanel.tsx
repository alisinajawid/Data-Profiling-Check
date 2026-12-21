"use client";

import { useEffect, useRef, useState } from "react";

import {
  ApiError,
  analyzeDataset,
  applySteps,
  getAnalysis,
  generateAIRecommendations,
  generateRecommendations,
  getAIStatus,
  getDatasetHistory,
  planRequest,
  previewSteps,
  rejectRecommendation,
} from "@/lib/api";
import { ui } from "@/lib/ui";
import type {
  AnalysisConfig,
  AnalysisReport,
  AppliedStep,
  Dataset,
  AIRun,
  AIStatus,
  Recommendation,
  RecommendationRef,
  Step,
  TransformPreview,
} from "@/lib/types";

import Link from "next/link";

import PreviewView from "./PreviewView";
import PlanBox from "./PlanBox";
import RecipePicker from "./RecipePicker";
import AISuggestions from "./AISuggestions";
import RecommendationsPanel from "./RecommendationsPanel";
import StepForm, { buildStep, emptyDraft, type Draft } from "./StepForm";

/** Where previewed steps came from, when they are not a step the user built by hand. */
interface Origin {
  ref?: RecommendationRef; // set for suggestions and plans, so apply records the source
  title: string;
}

type Phase =
  | { kind: "editing" }
  | { kind: "previewing" }
  | { kind: "previewed"; preview: TransformPreview; steps: Step[]; origin?: Origin }
  | { kind: "applying"; preview: TransformPreview; steps: Step[]; origin?: Origin }
  | { kind: "checking" };

interface Failure {
  message: string;
  code?: string;
  stale?: boolean; // the data changed since the preview: preview again
  refresh?: boolean; // the suggestions are out of date: load them again
}

function failure(error: unknown, fallback: string, fromSuggestion = false): Failure {
  if (!(error instanceof ApiError)) return { message: fallback };
  const outdated =
    error.code === "version_conflict" ||
    error.code === "preview_mismatch" ||
    error.code === "recommendation_mismatch" ||
    error.code === "recommendation_closed";
  return {
    message: error.message,
    code: error.code,
    stale: outdated && !fromSuggestion,
    refresh: outdated && fromSuggestion,
  };
}

/**
 * Clean a dataset one step at a time (A2): choose a step, preview it, approve it,
 * apply it (a new version), and the checks run again on the new version.
 */
export default function CleanPanel({
  dataset: initial,
  config,
  issuesBefore,
  onChanged,
}: {
  dataset: Dataset;
  /** The rules to re-check with; default: those of the dataset's latest report. */
  config?: AnalysisConfig;
  /** Issue count of the report the user is looking at, for the before/after line. */
  issuesBefore?: number;
  onChanged?: () => void;
}) {
  const [dataset, setDataset] = useState(initial);
  const columns = dataset.versions.find((v) => v.number === dataset.current_version)?.columns ?? [];
  const [draft, setDraft] = useState<Draft>(() => emptyDraft(columns));
  const [phase, setPhase] = useState<Phase>({ kind: "editing" });
  const [approved, setApproved] = useState(false);
  const [error, setError] = useState<Failure | null>(null);
  const [report, setReport] = useState<AnalysisReport | null>(null);
  const [baseline, setBaseline] = useState<number | undefined>(issuesBefore);
  const [steps, setSteps] = useState<AppliedStep[]>([]);
  const [recs, setRecs] = useState<Recommendation[] | null>(null);
  const [recsLoading, setRecsLoading] = useState(false);
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null);
  const [aiRun, setAiRun] = useState<AIRun | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const previewBox = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    getDatasetHistory(dataset.id)
      .then(({ data }) => !cancelled && setSteps(data.steps))
      .catch(() => undefined); // the history is extra information; the panel works without it
    return () => {
      cancelled = true;
    };
  }, [dataset.id]);

  useEffect(() => {
    let cancelled = false;
    getAIStatus()
      .then(({ data }) => !cancelled && setAiStatus(data))
      .catch(() => undefined); // no AI information: the rule-based suggestions still work
    return () => {
      cancelled = true;
    };
  }, []);

  // Open with the suggestions already loaded: that is what this page is for.
  const loadedOnce = useRef(false);
  useEffect(() => {
    if (loadedOnce.current) return;
    loadedOnce.current = true;
    void loadSuggestions();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when the panel opens
  }, []);

  const busy = phase.kind === "previewing" || phase.kind === "applying" || phase.kind === "checking";
  const ready = buildStep(draft);

  function edit(next: Draft) {
    setDraft(next);
    setApproved(false);
    setError(null);
    if (phase.kind === "previewed") setPhase({ kind: "editing" }); // a changed step needs a new preview
  }

  async function preview(on: Dataset = dataset) {
    if (!ready.step) return;
    const steps = [ready.step];
    setPhase({ kind: "previewing" });
    setError(null);
    setApproved(false);
    try {
      const { data } = await previewSteps(on.id, on.current_version, steps);
      setPhase({ kind: "previewed", preview: data, steps });
    } catch (err) {
      setPhase({ kind: "editing" });
      setError(failure(err, "Could not preview the step."));
    }
  }

  /** The data changed elsewhere (another tab or panel): load the newest version, then preview on it. */
  async function previewOnLatest() {
    try {
      const { data } = await getDatasetHistory(dataset.id);
      const latest = { ...dataset, current_version: data.current_version, versions: data.versions, status: data.status };
      setDataset(latest);
      setSteps(data.steps);
      await preview(latest);
    } catch (err) {
      setError(failure(err, "Could not load the newest version."));
    }
  }

  async function rulesForCheck(): Promise<AnalysisConfig | undefined> {
    if (config) return config;
    const latest = dataset.analyses[0];
    if (!latest) return undefined;
    const { data } = await getAnalysis(latest.id);
    if (baseline === undefined) setBaseline(data.summary.quality_issue_count);
    return data.config;
  }

  /** Suggested fixes for the current version; the checks are run first when no report exists yet. */
  async function loadSuggestions(on: Dataset = dataset) {
    setRecsLoading(true);
    setError(null);
    try {
      let result;
      try {
        result = await generateRecommendations(on.id);
      } catch (err) {
        if (!(err instanceof ApiError) || err.code !== "analysis_required") throw err;
        const rules = await rulesForCheck();
        const { data: checked } = await analyzeDataset(on.id, rules);
        setReport(checked);
        onChanged?.(); // the tabs' counts come from the new report
        result = await generateRecommendations(on.id);
      }
      setRecs(result.data.items);
      setAiRun(result.data.ai_run ?? null);
    } catch (err) {
      setError(failure(err, "Could not load suggestions."));
    } finally {
      setRecsLoading(false);
    }
  }

  /** AI suggestions for the current report; they join the list once the safety checks pass them. */
  async function askAI() {
    setAiLoading(true);
    setError(null);
    try {
      const { data } = await generateAIRecommendations(dataset.id);
      setRecs(data.items);
      setAiRun(data.ai_run ?? null);
    } catch (err) {
      setError(failure(err, "Could not get AI suggestions.", true));
    } finally {
      setAiLoading(false);
    }
  }

  /** Preview steps that were planned elsewhere: a suggestion, a plain-language plan or a recipe. */
  async function previewPlanned(planned: Step[], origin: Origin) {
    setPhase({ kind: "previewing" });
    setError(null);
    setApproved(false);
    try {
      const { data } = await previewSteps(dataset.id, dataset.current_version, planned);
      setPhase({ kind: "previewed", preview: data, steps: planned, origin });
      setTimeout(() => previewBox.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 0);
    } catch (err) {
      setPhase({ kind: "editing" });
      setError(failure(err, "Could not preview the steps.", true));
    }
  }

  function previewSuggestion(rec: Recommendation, alternative?: number) {
    const planned = alternative === undefined ? rec.steps : rec.alternatives[alternative].steps;
    const title = alternative === undefined ? rec.title : rec.alternatives[alternative].label;
    return previewPlanned(planned, { ref: { id: rec.id, alternative }, title });
  }

  /** Ask for a plan; the checks are run first when this version has no report yet. */
  async function plan(text: string) {
    try {
      return (await planRequest(dataset.id, text)).data;
    } catch (err) {
      if (!(err instanceof ApiError) || err.code !== "analysis_required") throw err;
      const { data: checked } = await analyzeDataset(dataset.id, await rulesForCheck());
      setReport(checked);
      onChanged?.();
      return (await planRequest(dataset.id, text)).data;
    }
  }

  async function dismissSuggestion(rec: Recommendation) {
    setError(null);
    try {
      const { data } = await rejectRecommendation(dataset.id, rec.id);
      setRecs((old) => old?.map((r) => (r.id === data.id ? data : r)) ?? old);
    } catch (err) {
      setError(failure(err, "Could not dismiss the suggestion.", true));
    }
  }

  async function apply() {
    if (phase.kind !== "previewed") return;
    const { preview, steps: planned, origin } = phase;
    setPhase({ kind: "applying", preview, steps: planned, origin });
    setError(null);
    try {
      const rules = await rulesForCheck();
      const { data } = await applySteps(dataset.id, preview, planned, preview.removes_data && approved, origin?.ref);
      setDataset(data.dataset);
      setSteps((old) => [...old, ...data.steps]);
      const nextColumns = data.dataset.versions.at(-1)?.columns ?? columns;
      setDraft({ ...emptyDraft(nextColumns), operation: draft.operation });
      setApproved(false);
      onChanged?.();

      setPhase({ kind: "checking" });
      const { data: checked } = await analyzeDataset(dataset.id, rules);
      setReport(checked);
      setPhase({ kind: "editing" });
      onChanged?.();
      if (recs !== null) await loadSuggestions(data.dataset); // suggestions are per version
    } catch (err) {
      setPhase({ kind: "editing" });
      setError(failure(err, "Could not apply the step.", origin !== undefined));
    }
  }

  const primary = ui.primary;
  const secondary = ui.secondary;

  const shown = phase.kind === "previewed" || phase.kind === "applying" ? phase.preview : null;
  const canApply =
    phase.kind === "previewed" && shown!.changes_anything && (!shown!.removes_data || approved);
  const issuesAfter = report?.summary.quality_issue_count;

  const rows = dataset.versions.at(-1)?.row_count ?? 0;
  return (
    <section className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-line bg-surface px-4 py-3 text-sm">
        <span className="font-medium text-ink">
          Version {dataset.current_version} · {rows.toLocaleString()} rows
        </span>
        {report && issuesAfter !== undefined && (
          <span className={issuesAfter > 0 ? "text-fail" : "text-pass"}>
            {issuesAfter} problem value(s)
            {baseline !== undefined && issuesAfter < baseline && (
              <span className="text-muted"> · {baseline - issuesAfter} fixed since you started</span>
            )}
          </span>
        )}
        {steps.length > 0 && <span className="text-muted">{steps.length} step(s) applied</span>}
        <span className="ml-auto flex gap-4 text-xs">
          <Link className={ui.link} href={`/app/datasets/${dataset.id}/quality`}>Checks</Link>
          <Link className={ui.link} href={`/app/datasets/${dataset.id}/history`}>History</Link>
          <Link className={ui.link} href={`/app/datasets/${dataset.id}/data`}>Rows</Link>
        </span>
      </div>

      {error && (
        <div className="rounded-md border border-fail/25 bg-fail-soft p-3 text-sm">
          <p className="font-medium text-fail">{error.message}</p>
          {error.code && <p className="mt-1 font-mono text-xs text-fail">{error.code}</p>}
          {error.refresh && (
            <button type="button" className="mt-2 text-xs underline" onClick={() => void loadSuggestions()}>
              Refresh the suggestions
            </button>
          )}
          {error.stale && (
            <button type="button" className="mt-2 text-xs underline" onClick={() => void previewOnLatest()}>
              Preview again on the current version
            </button>
          )}
        </div>
      )}
      {phase.kind === "checking" && <p className="text-sm text-ink-2">Running the checks on the new version …</p>}

      <PlanBox
        busy={busy}
        plan={plan}
        onPlan={(result, text) =>
          void previewPlanned(result.steps, {
            ref: result.recommendation_id ? { id: result.recommendation_id } : undefined,
            title: result.explanation || text,
          })
        }
        extra={<RecipePicker busy={busy} onUse={(recipe) => void previewPlanned(recipe.steps, { title: `Recipe: ${recipe.name}` })} />}
      />

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-[15px] font-semibold text-ink">Suggested fixes</h2>
              <p className="text-sm text-muted">From the checks of this version. You preview and approve each one.</p>
            </div>
            <button type="button" className={`${secondary} ${ui.small}`} disabled={busy || recsLoading || aiLoading} onClick={() => void loadSuggestions()}>
              {recsLoading ? "Looking at the findings…" : recs === null ? "Suggest fixes" : "Refresh"}
            </button>
          </div>
          {recs !== null && (
            <AISuggestions
              status={aiStatus}
              run={aiRun}
              loading={aiLoading}
              busy={busy || recsLoading}
              onAsk={() => void askAI()}
            />
          )}
          {recs !== null && (
            <RecommendationsPanel
              items={recs}
              busy={busy || recsLoading || aiLoading}
              onPreview={(rec, alternative) => void previewSuggestion(rec, alternative)}
              onDismiss={(rec) => void dismissSuggestion(rec)}
            />
          )}
        </div>

        <div className="flex flex-col gap-4 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
          {shown && (
            <div
              ref={previewBox}
              className="flex flex-col gap-3 rounded-lg border border-accent/40 bg-surface p-4 shadow-[0_0_0_3px_var(--color-accent-soft)]"
            >
              <div className="flex flex-col gap-0.5">
                <p className="text-[15px] font-semibold text-ink">Preview</p>
                <p className="text-xs text-muted">On version {shown.version}. Nothing has changed yet.</p>
              </div>
              {(phase.kind === "previewed" || phase.kind === "applying") && phase.origin && (
                <p className="text-sm text-ink-2">From: {phase.origin.title}</p>
              )}
              {shown.steps.map((step) => (
                <PreviewView key={step.index} step={step} />
              ))}
              {shown.changes_anything ? (
                <div className="flex flex-col gap-2 border-t border-line pt-3">
                  {shown.removes_data && (
                    <label className="flex items-start gap-2 text-sm text-ink">
                      <input
                        type="checkbox"
                        className="mt-1"
                        checked={approved}
                        disabled={busy}
                        onChange={(e) => setApproved(e.target.checked)}
                      />
                      I have checked the rows/values above and approve removing them.
                    </label>
                  )}
                  <div className="flex flex-wrap gap-3">
                    <button type="button" className={primary} disabled={!canApply} onClick={() => void apply()}>
                      {phase.kind === "applying" ? "Applying…" : `Approve and apply → version ${shown.result_version}`}
                    </button>
                    <button type="button" className={secondary} disabled={busy} onClick={() => setPhase({ kind: "editing" })}>
                      Reject
                    </button>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-muted">Nothing to apply: this step would not change the data.</p>
              )}
            </div>
          )}
          {!shown && (
            <div className="flex flex-col items-center gap-1 rounded-lg border border-dashed border-line-strong bg-canvas px-6 py-8 text-center">
              <p className="text-[15px] font-semibold text-ink">
                {phase.kind === "previewing" ? "Preparing the preview…" : "Nothing to preview yet"}
              </p>
              <p className="max-w-sm text-sm text-muted">
                Choose “Preview this fix”, make a plan above, or build a step below. You see every change here before
                anything is applied.
              </p>
            </div>
          )}
          {!shown && (
            <details className="rounded-lg border border-line bg-surface p-4" open={recs !== null && recs.every((r) => r.decision !== "pending")}>
              <summary className="cursor-pointer text-[15px] font-semibold text-ink">Or build a step yourself</summary>
              <div className="mt-4">
                <StepForm columns={columns} draft={draft} onChange={edit} />
                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button type="button" className={secondary} disabled={busy || !ready.step} onClick={() => void preview()}>
                    {phase.kind === "previewing" ? "Previewing…" : "Preview"}
                  </button>
                  {ready.error && <span className="text-xs text-muted">{ready.error}</span>}
                </div>
              </div>
            </details>
          )}
        </div>
      </div>
    </section>
  );
}
