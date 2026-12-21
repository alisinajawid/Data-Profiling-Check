/**
 * TypeScript mirror of the backend schemas in backend/app/schemas/.
 * Keep the two in sync: when a Pydantic model changes, change its type here.
 * The full contract with examples is in docs/api-contract.md.
 */

// ---------- common ----------

/** A cell value as JSON. Dates arrive as ISO strings. */
export type CellValue = string | number | boolean | null;

export type ColumnType =
  | "numeric"
  | "text"
  | "categorical"
  | "date"
  | "identifier"
  | "boolean"
  | "empty";

export interface ErrorBody {
  code: string;
  message: string;
  details?: unknown;
  request_id?: string | null;
}

export interface ErrorResponse {
  error: ErrorBody;
}

// ---------- request: analysis config ----------

export interface RangeRule {
  column: string;
  min?: number | null;
  max?: number | null;
}

export interface TypeRule {
  column: string;
  expected_type: ColumnType;
}

export interface DateRule {
  column: string;
  format?: string | null;
}

export interface ProductRule {
  name: string;
  total_column: string;
  factor_columns: string[];
  tolerance?: number;
}

export interface AnomalySettings {
  columns?: string[] | null;
  iqr_multiplier?: number;
  use_isolation_forest?: boolean;
  isolation_forest_contamination?: number;
  random_state?: number;
}

/** Sent as a JSON string in the `config` field of the upload form. All fields optional. */
export interface AnalysisConfig {
  record_id_column?: string | null;
  required_columns?: string[];
  key_columns?: string[];
  check_duplicate_rows?: boolean;
  range_rules?: RangeRule[];
  type_rules?: TypeRule[];
  date_rules?: DateRule[];
  consistency_rules?: ProductRule[];
  anomaly?: AnomalySettings;
  sheet_name?: string | null;
}

// ---------- response: dataset and profile ----------

export type FileFormat = "csv" | "xlsx";

export interface DatasetInfo {
  file_name: string;
  file_format: FileFormat;
  size_bytes: number;
  sheet_name: string | null;
  row_count: number;
  column_count: number;
  columns: string[];
}

/** Over the values that are numbers; rounded to 6 decimals. */
export interface NumericStats {
  /** How many numeric values the statistics use. */
  count: number;
  min: number;
  max: number;
  mean: number;
  median: number;
  /** Sample standard deviation (n - 1); null for a single value. */
  std: number | null;
  /** 25th / 75th percentile, linear interpolation. */
  q1: number;
  q3: number;
}

export interface ColumnProfile {
  name: string;
  inferred_type: ColumnType;
  /** Plain-language explanation of the inferred type. */
  type_reason: string | null;
  missing_count: number;
  missing_ratio: number;
  distinct_count: number;
  numeric_stats: NumericStats | null;
  sample_values: CellValue[];
}

export interface DatasetProfile {
  row_count: number;
  column_count: number;
  missing_cell_count: number;
  missing_cell_ratio: number;
  /** How many columns have each inferred type. */
  type_counts: Partial<Record<ColumnType, number>>;
  columns: ColumnProfile[];
}

// ---------- response: quality checks ----------

export type QualityDimension = "completeness" | "uniqueness" | "validity" | "consistency";
export type CheckStatus = "passed" | "failed" | "skipped";

export interface Evidence {
  /** 1-based, counting data rows only (header excluded). */
  row_number: number;
  record_id: string | null;
  column: string | null;
  value: CellValue;
  reason: string;
}

export interface CheckResult {
  check_id: string;
  dimension: QualityDimension;
  column: string | null;
  rule: string;
  status: CheckStatus;
  evaluated_count: number;
  failed_count: number;
  evidence: Evidence[];
  evidence_truncated: boolean;
  message: string | null;
}

// ---------- response: anomalies ----------

export type AnomalyMethod = "iqr" | "isolation_forest";

export interface AnomalyFlag {
  row_number: number;
  record_id: string | null;
  column: string | null;
  value: number | null;
  reason: string;
  lower_bound: number | null;
  upper_bound: number | null;
  score: number | null;
}

export interface AnomalyResult {
  method: AnomalyMethod;
  columns_checked: string[];
  /** IQR: iqr_multiplier, fences per column; forest: contamination, n_estimators, random_state.
   *  skipped_columns: columns that could not be scanned, with the reason. */
  parameters: Record<string, unknown>;
  /** All flags found; `flags` may be capped (see flags_truncated). */
  flag_count: number;
  flags: AnomalyFlag[];
  flags_truncated: boolean;
  note: string;
}

// ---------- response: report ----------

export interface ReportSummary {
  checks_run: number;
  checks_failed: number;
  checks_skipped: number;
  quality_issue_count: number;
  anomaly_flag_count: number;
}

export interface AnalysisReport {
  report_id: string;
  /** ISO 8601 timestamp (UTC). */
  created_at: string;
  dataset: DatasetInfo;
  config: AnalysisConfig;
  profile: DatasetProfile;
  quality_checks: CheckResult[];
  anomalies: AnomalyResult[];
  summary: ReportSummary;
  processing_time_ms: number;
}

export interface ReportListItem {
  report_id: string;
  created_at: string;
  file_name: string;
  row_count: number;
  quality_issue_count: number;
  anomaly_flag_count: number;
}

export interface ReportListResponse {
  items: ReportListItem[];
  total: number;
}

// ---------- accounts, workspaces, datasets (A1) ----------

export interface Workspace {
  id: string;
  name: string;
  created_at: string;
}

export interface Me {
  user_id: string;
  email: string | null;
  /** "dev" = no sign-in (local only), "supabase" = signed in. */
  auth_mode: "dev" | "supabase";
  workspaces: Workspace[];
}

export interface DatasetVersion {
  number: number;
  parent_number: number | null;
  /** "upload" for version 1; the step name for later versions. */
  created_by: string;
  row_count: number;
  column_count: number;
  columns: string[];
  created_at: string;
}

export interface AnalysisSummary {
  /** Equals the report's report_id. */
  id: string;
  dataset_id: string;
  version_number: number;
  checks_failed: number;
  quality_issue_count: number;
  anomaly_flag_count: number;
  processing_time_ms: number;
  created_at: string;
}

export type DatasetStatus = "active" | "expired" | "deleted";

export interface Dataset {
  id: string;
  workspace_id: string;
  file_name: string;
  file_format: FileFormat;
  size_bytes: number;
  sheet_name: string | null;
  current_version: number;
  /** active: files available · expired/deleted: files removed, reports kept. */
  status: DatasetStatus;
  created_at: string;
  expires_at: string;
  versions: DatasetVersion[];
  analyses: AnalysisSummary[];
}

export interface DatasetList {
  items: Dataset[];
  total: number;
}

// ---------- cleaning steps (A2) ----------

export type DateFormat =
  | "YYYY-MM-DD"
  | "YYYY-MM-DD hh:mm:ss"
  | "YYYY-MM-DDThh:mm:ss"
  | "YYYY-MM-DD hh:mm"
  | "DD.MM.YYYY"
  | "DD.MM.YYYY hh:mm"
  | "DD/MM/YYYY"
  | "MM/DD/YYYY"
  | "YYYY/MM/DD";

/** One cleaning step. Mirrors the discriminated union in backend/app/schemas/transforms.py. */
export type Step =
  | { operation: "remove_duplicates"; columns?: string[] | null; keep?: "first" | "last" }
  | { operation: "remove_empty_rows" }
  | { operation: "trim_whitespace"; columns: string[]; collapse_inner?: boolean }
  | { operation: "change_case"; columns: string[]; case: "lower" | "upper" | "title" }
  | { operation: "replace_values"; column: string; from_value: string; to_value: string; match_case?: boolean }
  | {
      operation: "handle_missing";
      column: string;
      strategy: "flag" | "fill" | "drop_rows";
      fill_value?: string | null;
      flag_column?: string | null;
    }
  | { operation: "convert_type"; column: string; target: "number" | "date" | "boolean" | "text" }
  | { operation: "standardize_dates"; column: string; input_format?: DateFormat | "auto"; output_format?: DateFormat }
  | { operation: "map_categories"; column: string; mapping: Record<string, string>; ignore_case?: boolean }
  | { operation: "rename_drop_columns"; rename?: Record<string, string>; drop?: string[] };

export type StepOperation = Step["operation"];

export interface CellChange {
  row_number: number;
  column: string;
  before: CellValue;
  after: CellValue;
}

export interface RemovedRow {
  row_number: number;
  values: Record<string, CellValue>;
}

export interface ValueProblem {
  row_number: number;
  column: string;
  value: CellValue;
  reason: string;
}

export interface StepPreview {
  index: number;
  operation: StepOperation;
  label: string;
  summary: string;
  removes_data: boolean;
  rows_before: number;
  rows_after: number;
  rows_removed: number;
  columns_before: string[];
  columns_after: string[];
  columns_added: string[];
  columns_removed: string[];
  columns_renamed: Record<string, string>;
  cells_changed: number;
  /** Examples only (capped); the counts above are complete. */
  changes: CellChange[];
  removed_rows: RemovedRow[];
  problem_count: number;
  problems: ValueProblem[];
}

export interface TransformPreview {
  dataset_id: string;
  version: number;
  result_version: number;
  /** Send back with apply: ties the approval to these exact steps and version. */
  preview_id: string;
  removes_data: boolean;
  changes_anything: boolean;
  steps: StepPreview[];
}

export interface AppliedStep {
  id: string;
  dataset_id: string;
  from_version: number;
  to_version: number;
  operation: StepOperation;
  parameters: Record<string, unknown>;
  summary: string;
  removes_data: boolean;
  rows_before: number;
  rows_after: number;
  cells_changed: number;
  source: string;
  /** Set when the step came from a recommendation (A3). */
  recommendation_id?: string | null;
  approved_by: string;
  approved_at: string;
}

export interface ApplyResult {
  dataset: Dataset;
  steps: AppliedStep[];
}

export interface DatasetHistoryResponse {
  dataset_id: string;
  file_name: string;
  status: DatasetStatus;
  current_version: number;
  versions: DatasetVersion[];
  steps: AppliedStep[];
}

export interface RowsPage {
  version: number;
  columns: string[];
  total_rows: number;
  offset: number;
  /** Each row also has "_row": its 1-based row number. */
  rows: Record<string, CellValue>[];
}

// ---------- recommendations (A3) ----------

export interface FindingRef {
  kind: "quality_check" | "anomaly" | "data_scan";
  id: string;
  columns: string[];
  count: number;
  rows: number[];
  examples: string[];
}

export interface RecommendationAlternative {
  label: string;
  description: string;
  steps: Step[];
  removes_data: boolean;
}

export interface Recommendation {
  id: string;
  dataset_id: string;
  analysis_id: string | null;
  version: number;
  stale: boolean;
  rule_id: string;
  source: "rule" | "ai";
  kind: "fix" | "review";
  title: string;
  explanation: string;
  risks: string[];
  finding: FindingRef;
  /** Empty for kind "review". */
  steps: Step[];
  alternatives: RecommendationAlternative[];
  removes_data: boolean;
  cells_changed: number;
  rows_removed: number;
  decision: "pending" | "accepted" | "rejected";
  created_at: string;
  decided_at: string | null;
  /** Set for source "ai": which model and prompt version wrote it (A5). */
  ai?: AIMeta | null;
}

export interface AIMeta {
  provider: string;
  model: string;
  prompt: string;
  prompt_version: number;
  run_id: string;
}

export interface BlockedSuggestion {
  finding_id: string;
  title: string;
  reasons: { code: string; message: string }[];
}

/** The outcome of one request for AI suggestions (A5). */
export interface AIRun {
  id: string;
  analysis_id: string | null;
  version: number;
  /** unavailable: no provider answered, so only rule-based suggestions are shown. */
  status: "ok" | "partial" | "all_blocked" | "no_suggestions" | "unavailable";
  provider: string | null;
  model: string | null;
  prompt: string;
  prompt_version: number;
  latency_ms: number;
  findings_sent: number;
  suggested: number;
  accepted: number;
  blocked: BlockedSuggestion[];
  message: string | null;
  created_at: string;
}

export interface RecommendationList {
  dataset_id: string;
  version: number;
  analysis_id: string | null;
  items: Recommendation[];
  ai_run?: AIRun | null;
}

/** Which recommendation (and alternative) a previewed step list came from. */
export interface RecommendationRef {
  id: string;
  alternative?: number;
}

// ---------- AI providers (A4) ----------

export interface ProviderStatus {
  name: string;
  model: string;
  state: "ready" | "resting" | "missing_key";
  detail: string | null;
  resting_seconds: number;
}

export interface AIStatus {
  enabled: boolean;
  providers: ProviderStatus[];
  prompts: { name: string; version: number }[];
  usage: { calls_24h: number; errors_24h: number; fallbacks_24h: number; by_provider: Record<string, number> };
}

export interface PingResult {
  ok: boolean;
  provider: string;
  model: string;
  fallback_used: boolean;
  attempts: number;
  latency_ms: number;
  failures: { provider: string; kind: string }[];
}

/** backend/app/schemas/plan.py */
export interface PlanResult {
  status: "ok" | "blocked" | "no_plan" | "unavailable";
  version: number;
  steps: Step[];
  explanation: string;
  message: string | null;
  blocked: { code: string; message: string }[];
  removes_data: boolean;
  recommendation_id: string | null;
  provider: string | null;
  model: string | null;
}

/** backend/app/schemas/recipes.py */
export interface Recipe {
  id: string;
  name: string;
  steps: Step[];
  created_at: string;
}

/** backend/app/schemas/ai_assist.py */
export interface RulesResult {
  status: "ok" | "no_rules" | "unavailable";
  config: AnalysisConfig | null;
  reasons: { rule: string; why: string }[];
  dropped: { rule: string; reason: string }[];
  message: string | null;
  provider: string | null;
  model: string | null;
}

export interface AskResult {
  status: "ok" | "unavailable";
  answer: string;
  message: string | null;
  provider: string | null;
  model: string | null;
}
