import { API_BASE_PATH } from "@/config/api";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly body: unknown,
  ) {
    super(`API request failed with status ${status}`);
    this.name = "ApiError";
  }

  /** FastAPI's `detail` message, when it is a plain string. */
  get detail(): string | undefined {
    const detail = (this.body as { detail?: unknown } | null)?.detail;
    return typeof detail === "string" ? detail : undefined;
  }

  /** Stable machine-readable reason (`invalid_credentials`, `token_expired`, ...). */
  get code(): string | undefined {
    const code = (this.body as { code?: unknown } | null)?.code;
    return typeof code === "string" ? code : undefined;
  }

  /** Seconds from a 429's `Retry-After` header, when present. */
  retryAfter?: number;

  /**
   * Per-field messages from a FastAPI 422 (`{detail: [{loc, msg}]}`), keyed by
   * the last `loc` segment. Pydantic's "Value error, " prefix is removed.
   */
  get fieldErrors(): Record<string, string[]> {
    const detail = (this.body as { detail?: unknown } | null)?.detail;
    const result: Record<string, string[]> = {};
    if (this.status !== 422 || !Array.isArray(detail)) return result;
    for (const item of detail) {
      const loc = (item as { loc?: unknown }).loc;
      const msg = (item as { msg?: unknown }).msg;
      if (!Array.isArray(loc) || typeof msg !== "string") continue;
      const field = String(loc[loc.length - 1] ?? "");
      (result[field] ??= []).push(msg.replace(/^Value error, /, ""));
    }
    return result;
  }
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

/**
 * CSRF token of the current session (from `/auth/me`). Kept in memory only and
 * sent as `X-CSRF-Token` on every state-changing request.
 */
let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export interface ApiRequestInit extends Omit<RequestInit, "body"> {
  /** Serialized as a JSON request body. */
  json?: unknown;
}

/** Minimal typed JSON fetch wrapper for the Chessway API. */
export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const method = (rest.method ?? "GET").toUpperCase();
  const response = await fetch(`${API_BASE_PATH}${path}`, {
    ...rest,
    method,
    // Session cookies are first-party: the API is served through the /api proxy.
    credentials: "same-origin",
    body: json === undefined ? undefined : JSON.stringify(json),
    headers: {
      Accept: "application/json",
      ...(json === undefined ? {} : { "Content-Type": "application/json" }),
      ...(!SAFE_METHODS.has(method) && csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
      ...headers,
    },
  });
  if (response.status === 204) {
    return undefined as T;
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new ApiError(response.status, body);
    const retryAfter = Number(response.headers.get("Retry-After"));
    if (Number.isFinite(retryAfter) && retryAfter > 0) error.retryAfter = retryAfter;
    throw error;
  }
  return body as T;
}
