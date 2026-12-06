export const DEFAULT_AFTER_LOGIN = "/dashboard";

/**
 * Same rules as the backend's `safe_next_path`: only same-origin absolute paths,
 * never protocol-relative URLs, backslash tricks or API routes.
 */
export function safeNextPath(value: string | null | undefined): string {
  if (!value || value.length > 512) return DEFAULT_AFTER_LOGIN;
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\")) {
    return DEFAULT_AFTER_LOGIN;
  }
  if (/[\u0000-\u001f\u007f]/.test(value)) return DEFAULT_AFTER_LOGIN;
  if (value === "/api" || value.startsWith("/api/") || value.startsWith("/api?")) {
    return DEFAULT_AFTER_LOGIN;
  }
  // Never bounce back into the public auth pages after signing in.
  if (/^\/(?:login|register|forgot-password|reset-password)(?:[/?#]|$)/.test(value)) {
    return DEFAULT_AFTER_LOGIN;
  }
  return value;
}
