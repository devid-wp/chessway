import { API_BASE_PATH } from "@/config/api";
import { ApiError, apiFetch } from "@/services/api-client";
import type {
  ApiMessage,
  AuthProviders,
  RegisterRequest,
  SessionInfo,
  UsernameAvailability,
} from "@/types/api";

/** The current session, or `null` for anonymous visitors. */
export async function getSession(signal?: AbortSignal): Promise<SessionInfo | null> {
  try {
    return await apiFetch<SessionInfo>("/auth/me", { signal, cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export function getAuthProviders(signal?: AbortSignal): Promise<AuthProviders> {
  return apiFetch<AuthProviders>("/auth/providers", { signal, cache: "no-store" });
}

export function logout(options: { everywhere?: boolean } = {}): Promise<void> {
  const query = options.everywhere ? "?everywhere=true" : "";
  return apiFetch<void>(`/auth/logout${query}`, { method: "POST" });
}

/**
 * Full-page URL that starts Google sign-in. It must be a navigation (not fetch):
 * the backend redirects to Google and back.
 */
export function googleSignInUrl(options: { next?: string; intent?: "login" | "link" } = {}) {
  const params = new URLSearchParams();
  if (options.next) params.set("next", options.next);
  if (options.intent && options.intent !== "login") params.set("intent", options.intent);
  const query = params.toString();
  return `${API_BASE_PATH}/auth/google${query ? `?${query}` : ""}`;
}

// --- Email + password --------------------------------------------------------
// These endpoints are anonymous: no CSRF token exists yet. The backend checks
// the request's Origin instead, and only accepts JSON bodies.

/** Sign in; on success the session cookie is set and `refresh()` picks it up. */
export function loginWithPassword(email: string, password: string): Promise<SessionInfo> {
  return apiFetch<SessionInfo>("/auth/login", { method: "POST", json: { email, password } });
}

/** Create an account and sign it in; `refresh()` then picks up the new session. */
export function registerWithPassword(request: RegisterRequest): Promise<SessionInfo> {
  return apiFetch<SessionInfo>("/auth/register", { method: "POST", json: request });
}

export function requestPasswordReset(email: string): Promise<ApiMessage> {
  return apiFetch<ApiMessage>("/auth/password/forgot", { method: "POST", json: { email } });
}

/** Whether a reset link is still usable. Does not use it up. */
export function checkResetToken(token: string): Promise<ApiMessage> {
  return apiFetch<ApiMessage>("/auth/password/reset/check", { method: "POST", json: { token } });
}

export function resetPassword(
  token: string,
  password: string,
  passwordConfirm: string,
): Promise<ApiMessage> {
  return apiFetch<ApiMessage>("/auth/password/reset", {
    method: "POST",
    json: { token, password, password_confirm: passwordConfirm },
  });
}

/** Username availability for the sign-up form (no session needed). */
export function checkUsernamePublic(username: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ username });
  return apiFetch<UsernameAvailability>(`/auth/username-availability?${query}`, { signal });
}
