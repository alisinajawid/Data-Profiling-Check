/**
 * Small client for the FastAPI backend.
 * The base URL comes from NEXT_PUBLIC_API_BASE_URL (see frontend/.env.example).
 * Request and response types live in ./types.ts (mirrors backend/app/schemas).
 */

import type { AnalysisConfig, AnalysisReport, ErrorResponse } from "./types";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api";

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

async function request<T>(path: string, init?: RequestInit): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...init?.headers },
    });
  } catch (error) {
    if (init?.signal?.aborted) throw error; // the caller cancelled; not a real failure
    throw new ApiError(
      `Cannot reach the backend at ${API_BASE_URL}. Is it running?`,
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
    // Not our error format, e.g. a proxy in front of the backend failed.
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
