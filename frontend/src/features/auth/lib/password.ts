/**
 * Client-side mirror of the backend password policy
 * (`app.core.passwords.password_problems`), for live feedback only. The API
 * is authoritative and also rejects common passwords this list can't know.
 */
export const PASSWORD_MAX_LENGTH = 128;
export const DEFAULT_PASSWORD_MIN_LENGTH = 10;

export interface PasswordCheck {
  id: "length" | "max" | "personal";
  label: string;
  met: boolean;
}

export function passwordChecks(
  password: string,
  { minLength, username, email }: { minLength: number; username?: string; email?: string },
): PasswordCheck[] {
  const normalized = password.normalize("NFKC");
  const lowered = normalized.toLowerCase();
  const name = (username ?? "").trim().toLowerCase();
  const local = (email ?? "").trim().toLowerCase().split("@")[0] ?? "";
  const personal =
    (name.length >= 3 && lowered.includes(name)) || (local.length >= 3 && lowered.includes(local));

  const checks: PasswordCheck[] = [
    {
      id: "length",
      label: `At least ${minLength} characters`,
      met: normalized.length >= minLength,
    },
    {
      id: "personal",
      label: "Doesn't contain your username or email",
      met: normalized.length > 0 && !personal,
    },
  ];
  if (normalized.length > PASSWORD_MAX_LENGTH) {
    checks.push({ id: "max", label: `At most ${PASSWORD_MAX_LENGTH} characters`, met: false });
  }
  return checks;
}

export function passwordMeetsChecks(checks: PasswordCheck[]): boolean {
  return checks.every((check) => check.met);
}

/** Loose syntax check for inline feedback; the API does the real validation. */
export function looksLikeEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}
