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
  parameters: Record<string, unknown>;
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
