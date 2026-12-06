import { ApiError } from "@/services/api-client";

/** User-facing text for the `?error=` codes the backend's OAuth callback emits. */
const MESSAGES: Record<string, string> = {
  access_denied: "Google sign-in was cancelled.",
  account_disabled: "This account is not active. Contact support if you think this is a mistake.",
  email_in_use:
    "An account with this email already exists. Sign in with your email and password, then link Google in Settings.",
  flow_expired: "The sign-in attempt took too long. Please try again.",
  google_unavailable: "Google sign-in is not configured on this server yet.",
  identity_in_use: "That Google account is already linked to a different Chessway account.",
  invalid_id_token: "Google's response could not be verified. Please try again.",
  invalid_request: "The sign-in response was incomplete. Please try again.",
  invalid_state: "The sign-in attempt could not be verified. Please start again from this page.",
  provider_error: "Google reported an error. Please try again.",
  provider_unreachable: "Couldn't reach Google. Check your connection and try again.",
  session_mismatch: "You were signed in to a different account. Please try linking again.",
  session_required: "Please sign in first.",
  token_exchange_failed: "Google sign-in could not be completed. Please try again.",
};

export function authErrorMessage(code: string | null | undefined): string | null {
  if (!code) return null;
  return MESSAGES[code] ?? "Sign-in failed. Please try again.";
}

/** Message for a failed email + password request (anything thrown by `apiFetch`). */
export function apiErrorMessage(
  error: unknown,
  fallback = "Something went wrong. Please try again.",
): string {
  if (!(error instanceof ApiError)) return "Can't reach Chessway right now. Check your connection.";
  if (error.status === 429) {
    const wait = error.retryAfter;
    if (!wait) return "Too many attempts. Please wait a moment and try again.";
    const minutes = Math.ceil(wait / 60);
    return wait < 90
      ? `Too many attempts. Try again in ${wait} seconds.`
      : `Too many attempts. Try again in ${minutes} minutes.`;
  }
  if (error.status === 403 && error.detail === "Untrusted origin") {
    return "This request was blocked for security reasons. Reload the page and try again.";
  }
  if (error.status >= 500 && error.code !== "email_unavailable") {
    return "Chessway is having trouble right now. Please try again.";
  }
  return error.detail ?? fallback;
}
