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
import { plural, ui } from "@/lib/ui";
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
      showPreview();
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
      showPreview();
    } catch (err) {
      setPhase({ kind: "editing" });
      setError(failure(err, "Could not preview the steps.", true));
    }
  }

  /** With two columns the preview is already in sight; on a narrow screen it is far below. */
  function showPreview() {
    if (window.matchMedia("(min-width: 1024px)").matches) return;
    setTimeout(() => previewBox.current?.scrollIntoView({ block: "start" }), 60); // once the preview is drawn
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

  const shown = phase.kind === "previewed" || phase.kind === "applying" ? phase.preview : null;
  const origin = phase.kind === "previewed" || phase.kind === "applying" ? phase.origin : undefined;
  const canApply =
    phase.kind === "previewed" && shown!.changes_anything && (!shown!.removes_data || approved);
  const issuesAfter = report?.summary.quality_issue_count;
  const fixed = baseline !== undefined && issuesAfter !== undefined ? Math.max(0, baseline - issuesAfter) : 0;
  const pending = recs?.filter((r) => r.decision === "pending" && r.kind === "fix").length ?? 0;
  const rows = dataset.versions.at(-1)?.row_count ?? 0;
  const base = `/app/datasets/${dataset.id}`;

  return (
    <section className="flex flex-col gap-6">
      <div className={`${ui.panel} flex flex-wrap items-center gap-x-8 gap-y-3 px-5 py-4`}>
        <div>
          <p className="text-lg font-semibold text-ink">
            {phase.kind === "checking"
              ? "Checking the new version…"
              : recs === null
                ? "Looking for fixes…"
                : pending
                  ? `${plural(pending, "suggested fix", "suggested fixes")} left`
                  : "No fixes left to review"}
          </p>
          <p className="tabular text-sm text-muted">
            Version {dataset.current_version} · {plural(rows, "row")}
            {steps.length > 0 && ` · ${plural(steps.length, "step")} applied`}
            {fixed > 0 && <span className="font-medium text-pass"> · {plural(fixed, "failing value")} fixed</span>}
          </p>
        </div>
        <span className="flex flex-wrap gap-2 sm:ml-auto">
          <Link className={ui.secondary} href={`${base}/history`}>
            See the steps
          </Link>
          <Link className={pending || recs === null ? ui.secondary : ui.primary} href={`${base}/data`}>
            {dataset.current_version > 1 ? "Get the cleaned data" : "Look at the rows"}
          </Link>
        </span>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-fail/25 bg-fail-soft p-4 text-sm">
          <p className="font-medium text-fail">{error.message}</p>
          {error.refresh && (
            <button type="button" className={`${ui.secondary} mt-3`} onClick={() => void loadSuggestions()}>
              Refresh the suggestions
            </button>
          )}
          {error.stale && (
            <button type="button" className={`${ui.secondary} mt-3`} onClick={() => void previewOnLatest()}>
              Preview again on the current version
            </button>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-5">
          <StepTitle number={1} title="Choose a change" text="Ask in your own words, or pick a suggested fix." />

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

          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-[15px] font-semibold text-ink">Suggested fixes</h3>
            <button type="button" className={ui.ghost} disabled={busy || recsLoading || aiLoading} onClick={() => void loadSuggestions()}>
              {recsLoading ? "Looking…" : "Refresh"}
            </button>
          </div>
          {recs !== null && (
            <RecommendationsPanel
              items={recs}
              busy={busy || recsLoading || aiLoading}
              onPreview={(rec, alternative) => void previewSuggestion(rec, alternative)}
              onDismiss={(rec) => void dismissSuggestion(rec)}
            />
          )}
          {recs !== null && (
            <AISuggestions
              status={aiStatus}
              run={aiRun}
              loading={aiLoading}
              busy={busy || recsLoading}
              onAsk={() => void askAI()}
            />
          )}

          <details className={ui.panel}>
            <summary className="cursor-pointer px-5 py-4 text-[15px] font-medium text-ink">Build a step yourself</summary>
            <div className="border-t border-line p-5">
              <StepForm columns={columns} draft={draft} onChange={edit} />
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <button type="button" className={ui.primary} disabled={busy || !ready.step} onClick={() => void preview()}>
                  {phase.kind === "previewing" ? "Previewing…" : "Preview this step"}
                </button>
                {ready.error && <span className="text-sm text-muted">{ready.error}</span>}
              </div>
            </div>
          </details>
        </div>

        <div ref={previewBox} className="flex scroll-mt-20 flex-col gap-5 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:scroll-mt-6">
          <StepTitle number={2} title="Check it, then approve" text="Nothing changes until you approve it here." />
          {shown ? (
            <div className="flex min-h-0 flex-col rounded-lg border border-accent/50 bg-surface shadow-[0_0_0_3px_var(--color-accent-soft)]">
              <div className="flex min-h-0 flex-col gap-5 p-5 lg:overflow-y-auto">
                {origin && <p className="text-[15px] font-medium text-ink">{origin.title}</p>}
                {shown.steps.map((step, index) => (
                  <PreviewView key={step.index} step={step} position={shown.steps.length > 1 ? `Step ${index + 1} of ${shown.steps.length}` : undefined} />
                ))}
              </div>
              {/* Outside the scrolling part, so the decision is always in sight. */}
              <div className="flex flex-col gap-3 border-t border-line p-5">
                {!shown.changes_anything && <p className="text-sm text-muted">Nothing to apply: this step would not change the data.</p>}
                {shown.changes_anything && shown.removes_data && (
                  <label className="flex items-start gap-2.5 rounded-md bg-warn-soft px-3.5 py-3 text-sm text-ink">
                    <input
                      type="checkbox"
                      className="mt-0.5 h-4 w-4 accent-accent"
                      checked={approved}
                      disabled={busy}
                      onChange={(e) => setApproved(e.target.checked)}
                    />
                    I have checked what will be removed, and I approve it.
                  </label>
                )}
                <div className="flex flex-wrap gap-2">
                  {shown.changes_anything && (
                    <button type="button" className={`${ui.primary} px-4 py-2.5`} disabled={!canApply} onClick={() => void apply()}>
                      {phase.kind === "applying" ? "Applying…" : "Approve and apply"}
                    </button>
                  )}
                  <button type="button" className={`${ui.secondary} px-4 py-2.5`} disabled={busy} onClick={() => setPhase({ kind: "editing" })}>
                    {shown.changes_anything ? "Reject" : "Close"}
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="flex min-h-56 flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-line-strong bg-surface px-6 py-10 text-center" aria-live="polite">
              <p className="text-[15px] font-semibold text-ink">
                {phase.kind === "previewing"
                  ? "Preparing the preview…"
                  : phase.kind === "checking"
                    ? "Applied. Running the checks again…"
                    : steps.length > 0 && report
                      ? `Done. Version ${dataset.current_version} is saved.`
                      : "Nothing to preview yet"}
              </p>
              <p className="max-w-sm text-sm text-muted">
                {steps.length > 0 && report && phase.kind === "editing"
                  ? pending
                    ? "Choose the next change on the left."
                    : "You can download the cleaned data from the Data tab."
                  : "Choose a change on the left. You will see every cell and row it touches here."}
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function StepTitle({ number, title, text }: { number: number; title: string; text: string }) {
  return (
    <div className="flex items-start gap-3">
      <span className="tabular mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent text-sm font-semibold text-white">
        {number}
      </span>
      <div>
        <h2 className="text-lg font-semibold text-ink">{title}</h2>
        <p className="text-sm text-muted">{text}</p>
      </div>
    </div>
  );
}
