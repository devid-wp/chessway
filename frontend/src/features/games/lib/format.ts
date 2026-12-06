import { ApiError } from "@/services/api-client";

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 365 * 24 * 3600],
  ["month", 30 * 24 * 3600],
  ["week", 7 * 24 * 3600],
  ["day", 24 * 3600],
  ["hour", 3600],
  ["minute", 60],
];

/** "3 minutes ago", "yesterday", "just now". */
export function timeAgo(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000);
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

const gameDate = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
});
const gameDateTime = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "long",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export const formatGameDate = (iso: string) => gameDate.format(new Date(iso));
export const formatGameDateTime = (iso: string) => gameDateTime.format(new Date(iso));

export function capitalize(text: string): string {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

const CHESSCOM_MESSAGES: Record<string, string> = {
  chesscom_invalid_username:
    "Chess.com usernames are 3–25 characters: letters, digits, “_” or “-”.",
  chesscom_profile_not_found: "There's no Chess.com player with that username.",
  chesscom_profile_unavailable: "That Chess.com account is closed or its games aren't public.",
  chesscom_unavailable: "Chess.com isn't responding right now. Try again in a few minutes.",
  chesscom_rate_limited: "Chess.com is limiting requests right now. Try again in a few minutes.",
  chesscom_already_connected: "Another Chess.com account is connected. Disconnect it first.",
  sync_in_progress: "An import is already running.",
  sync_cooldown: "You synced moments ago. Please wait a little before syncing again.",
  rate_limited: "Too many lookups. Please wait a moment and try again.",
  archives_failed: "Some months could not be imported. Sync again to retry them.",
  import_error: "The import stopped because of an error on our side. Try syncing again.",
};

/** A user-facing message for a Chess.com API failure (or an import error code). */
export function chesscomMessage(error: unknown, fallback = "Something went wrong."): string {
  if (typeof error === "string") return CHESSCOM_MESSAGES[error] ?? fallback;
  if (error instanceof ApiError) {
    const known = error.code ? CHESSCOM_MESSAGES[error.code] : undefined;
    if (known) return known;
    if (error.status === 422) return CHESSCOM_MESSAGES.chesscom_invalid_username ?? fallback;
    return error.detail ?? fallback;
  }
  return "Can't reach Chessway right now. Check your connection and try again.";
}
