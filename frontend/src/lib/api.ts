/**
 * Small client for the FastAPI backend.
 * The base URL comes from NEXT_PUBLIC_API_BASE_URL (see frontend/.env.example).
 * Request and response types live in ./types.ts (mirrors backend/app/schemas).
 */

import { supabase } from "./supabase";
import type {
  AIStatus,
  AnalysisConfig,
  AnalysisReport,
  ApplyResult,
  Dataset,
  DatasetHistoryResponse,
  DatasetList,
  ErrorResponse,
  Me,
  PingResult,
  PlanResult,
  RulesResult,
  AskResult,
  Recipe,
  Recommendation,
  RecommendationList,
  RecommendationRef,
  RowsPage,
  Step,
  TransformPreview,
} from "./types";

/** "/api" = through this site, which forwards to the backend (see next.config.ts). */
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

/** Mirrors backend/app/schemas/health.py */
export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
}

/** A response together with the backend's request id (for support and logs). */
export interface ApiResult<T> {
  data: T;
  requestId: string | null;
}

/**
 * Error thrown for any failed call. `code` matches the backend's error codes
 * (e.g. "file_too_large"); `network_error` means the backend was not reached.
 */
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly code: string,
    public readonly status?: number,
    public readonly requestId?: string | null,
    public readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function isErrorResponse(value: unknown): value is ErrorResponse {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const error = (value as { error: unknown }).error;
  return (
    typeof error === "object" &&
    error !== null &&
    typeof (error as { code?: unknown }).code === "string" &&
    typeof (error as { message?: unknown }).message === "string"
  );
}

/** The signed-in user's access token, sent to the backend on every call. */
async function authHeader(): Promise<Record<string, string>> {
  if (!supabase) return {}; // dev mode: the backend uses its local dev user
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function request<T>(path: string, init?: RequestInit): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...(await authHeader()), ...init?.headers },
    });
  } catch (error) {
    if (init?.signal?.aborted) throw error; // the caller cancelled; not a real failure
    throw new ApiError(
      "Cannot reach the server. Check your internet connection and try again.",
      "network_error",
    );
  }

  const requestId = response.headers.get("X-Request-ID");
  const body: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    if (isErrorResponse(body)) {
      const { code, message, details } = body.error;
      throw new ApiError(message, code, response.status, body.error.request_id ?? requestId, details);
    }
    // Not our error format: the forwarding in next.config.ts could not reach the backend.
    if ([500, 502, 503, 504].includes(response.status)) {
      throw new ApiError(
        process.env.NODE_ENV === "development"
          ? "Cannot reach the backend. Is it running (python -m uvicorn app.main:app --reload)?"
          : "The server is not answering right now. Try again in a minute.",
        "network_error",
        response.status,
        requestId,
      );
    }
    throw new ApiError(
      `Backend responded with ${response.status} ${response.statusText}`,
      "http_error",
      response.status,
      requestId,
    );
  }

  return { data: body as T, requestId };
}

export function getHealth(signal?: AbortSignal): Promise<ApiResult<HealthResponse>> {
  return request<HealthResponse>("/health", { cache: "no-store", signal });
}

/** Upload limits for a quick check in the browser. The backend always checks again. */
export const MAX_UPLOAD_MB = Number(process.env.NEXT_PUBLIC_MAX_UPLOAD_MB ?? "10");
export const ALLOWED_EXTENSIONS = [".csv", ".xlsx"] as const;

/** POST /api/analyses – upload a file (and optional rules) and get the report. */
export function createAnalysis(
  file: File,
  config?: AnalysisConfig,
  signal?: AbortSignal,
): Promise<ApiResult<AnalysisReport>> {
  const form = new FormData();
  form.append("file", file);
  if (config) form.append("config", JSON.stringify(config));
  // No Content-Type header: the browser sets multipart/form-data with its boundary.
  return request<AnalysisReport>("/analyses", { method: "POST", body: form, signal });
}

// ---------- accounts and datasets (A1) ----------

export function getMe(): Promise<ApiResult<Me>> {
  return request<Me>("/me", { cache: "no-store" });
}

/** Upload a file into the user's workspace: starts a dataset session at version 1. */
export function uploadDataset(
  file: File,
  options: { sheetName?: string; workspaceId?: string } = {},
): Promise<ApiResult<Dataset>> {
  const form = new FormData();
  form.append("file", file);
  if (options.sheetName) form.append("sheet_name", options.sheetName);
  if (options.workspaceId) form.append("workspace_id", options.workspaceId);
  return request<Dataset>("/datasets", { method: "POST", body: form });
}

/** Analyse the dataset's current version; the report is saved on the server. */
export function analyzeDataset(
  datasetId: string,
  config?: AnalysisConfig,
): Promise<ApiResult<AnalysisReport>> {
  return request<AnalysisReport>(`/datasets/${datasetId}/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: config ? JSON.stringify(config) : undefined,
  });
}

export function getDataset(datasetId: string): Promise<ApiResult<Dataset>> {
  return request<Dataset>(`/datasets/${datasetId}`, { cache: "no-store" });
}

export function listDatasets(): Promise<ApiResult<DatasetList>> {
  return request<DatasetList>("/datasets", { cache: "no-store" });
}

/** Reopen a saved report; works after the dataset's files have expired. */
export function getAnalysis(analysisId: string): Promise<ApiResult<AnalysisReport>> {
  return request<AnalysisReport>(`/analyses/${analysisId}`, { cache: "no-store" });
}

/** Delete the dataset's working copies now; saved reports stay. */
export function deleteDataset(datasetId: string): Promise<ApiResult<Dataset>> {
  return request<Dataset>(`/datasets/${datasetId}`, { method: "DELETE" });
}

// ---------- cleaning steps (A2) ----------

function postJson<T>(path: string, body: unknown): Promise<ApiResult<T>> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Preview steps on the given (current) version. Nothing is saved. */
export function previewSteps(
  datasetId: string,
  version: number,
  steps: Step[],
): Promise<ApiResult<TransformPreview>> {
  return postJson<TransformPreview>(`/datasets/${datasetId}/preview`, { version, steps });
}

/** Apply exactly the previewed steps; each step creates a new version. */
export function applySteps(
  datasetId: string,
  preview: TransformPreview,
  steps: Step[],
  confirmDataRemoval: boolean,
  recommendation?: RecommendationRef,
): Promise<ApiResult<ApplyResult>> {
  return postJson<ApplyResult>(`/datasets/${datasetId}/apply`, {
    version: preview.version,
    steps,
    preview_id: preview.preview_id,
    confirm_data_removal: confirmDataRemoval,
    recommendation_id: recommendation?.id,
    alternative_index: recommendation?.alternative,
  });
}

// ---------- recommendations (A3) ----------

/** Suggested fixes for the newest report of the current version (409 analysis_required if none). */
export function generateRecommendations(datasetId: string): Promise<ApiResult<RecommendationList>> {
  return postJson<RecommendationList>(`/datasets/${datasetId}/recommendations`, {});
}

/** Dismiss a suggestion; changes no data. */
/**
 * AI suggestions (A5) for the newest report of the current version. Sends a masked summary,
 * never the file. Blocked suggestions come back in ai_run.blocked; when no provider answers,
 * ai_run.status is "unavailable" and the list holds the rule-based suggestions only.
 */
export function generateAIRecommendations(datasetId: string): Promise<ApiResult<RecommendationList>> {
  return postJson<RecommendationList>(`/datasets/${datasetId}/recommendations/ai`, {});
}

export function rejectRecommendation(
  datasetId: string,
  recommendationId: string,
): Promise<ApiResult<Recommendation>> {
  return postJson<Recommendation>(`/datasets/${datasetId}/recommendations/${recommendationId}/reject`, {});
}

/** Versions and applied steps; still available after the files expire. */
export function getDatasetHistory(datasetId: string): Promise<ApiResult<DatasetHistoryResponse>> {
  return request<DatasetHistoryResponse>(`/datasets/${datasetId}/history`, { cache: "no-store" });
}

/** A page of rows of a version (default: the current one). */
export function getRows(
  datasetId: string,
  options: { version?: number; offset?: number; limit?: number } = {},
): Promise<ApiResult<RowsPage>> {
  const params = new URLSearchParams();
  if (options.version) params.set("version", String(options.version));
  params.set("offset", String(options.offset ?? 0));
  params.set("limit", String(options.limit ?? 20));
  return request<RowsPage>(`/datasets/${datasetId}/rows?${params}`, { cache: "no-store" });
}

// ---------- AI providers (A4) ----------

export function getAIStatus(): Promise<ApiResult<AIStatus>> {
  return request<AIStatus>("/ai/status", { cache: "no-store" });
}

/** Sends a tiny test prompt through the provider chain (uses a few tokens of a free quota). */
export function pingAI(): Promise<ApiResult<PingResult>> {
  return postJson<PingResult>("/ai/ping", {});
}

// ---------- plain-language plans (A6) ----------

/** Turn a request in everyday words into checked steps. Changes nothing. */
export function planRequest(datasetId: string, text: string): Promise<ApiResult<PlanResult>> {
  return postJson<PlanResult>(`/datasets/${datasetId}/plan`, { request: text });
}

// ---------- export and recipes (A8) ----------

/** Fetch a version with the sign-in token, then hand it to the browser as a file. */
export async function downloadDataset(datasetId: string, format: "csv" | "xlsx", version: number): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/datasets/${datasetId}/export?format=${format}&version=${version}`, {
    headers: await authHeader(),
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new ApiError(
      isErrorResponse(body) ? body.error.message : "Could not download the file.",
      isErrorResponse(body) ? body.error.code : "http_error",
      response.status,
    );
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name ?? `data.${format}`;
  link.click();
  URL.revokeObjectURL(url);
}

export function listRecipes(): Promise<ApiResult<Recipe[]>> {
  return request<Recipe[]>("/recipes", { cache: "no-store" });
}

export function saveRecipe(datasetId: string, name: string): Promise<ApiResult<Recipe>> {
  return postJson<Recipe>("/recipes", { dataset_id: datasetId, name });
}

export function deleteRecipe(recipeId: string): Promise<ApiResult<null>> {
  return request<null>(`/recipes/${recipeId}`, { method: "DELETE" });
}

// ---------------------------------------------------------------- A7: AI rules and questions

/** Suggested rules, checked against the table. Runs nothing. */
export function suggestRules(datasetId: string): Promise<ApiResult<RulesResult>> {
  return postJson<RulesResult>(`/datasets/${datasetId}/rules/suggest`, {});
}

export function askAboutData(datasetId: string, question: string): Promise<ApiResult<AskResult>> {
  return postJson<AskResult>(`/datasets/${datasetId}/ask`, { question });
}
