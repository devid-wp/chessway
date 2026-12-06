import type { UsernameAvailability } from "@/types/api";

/** Mirrors the backend rule (`app.modules.users.service.USERNAME_RE`). */
export const USERNAME_PATTERN = /^[A-Za-z][A-Za-z0-9_-]{2,19}$/;

export const USERNAME_HINT = "3–20 characters: letters, digits, _ or -, starting with a letter.";

export function isUsernameFormatValid(value: string): boolean {
  return USERNAME_PATTERN.test(value);
}

export function usernameProblemMessage(reason: UsernameAvailability["reason"]): string | null {
  switch (reason) {
    case "invalid":
      return USERNAME_HINT;
    case "reserved":
      return "This username is reserved.";
    case "taken":
      return "This username is already taken.";
    default:
      return null;
  }
}
