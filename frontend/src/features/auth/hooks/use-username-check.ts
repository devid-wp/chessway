"use client";

import { useEffect, useState } from "react";

import {
  isUsernameFormatValid,
  USERNAME_HINT,
  usernameProblemMessage,
} from "@/features/auth/lib/username";
import { checkUsername } from "@/services/users";
import type { UsernameAvailability } from "@/types/api";

type Checker = (username: string, signal?: AbortSignal) => Promise<UsernameAvailability>;

export type UsernameCheck =
  | { status: "idle" }
  | { status: "checking" }
  | { status: "available" }
  | { status: "unavailable"; message: string }
  | { status: "error" };

const DEBOUNCE_MS = 350;

/**
 * Live availability for `value`. `current` (the user's own username) is always
 * available. Format errors are reported locally without a request. `checker`
 * defaults to the signed-in endpoint; sign-up passes the public one.
 */
export function useUsernameCheck(
  value: string,
  current: string,
  checker: Checker = checkUsername,
): UsernameCheck {
  const [result, setResult] = useState<{ value: string; check: UsernameCheck } | null>(null);
  const trimmed = value.trim();
  const isOwn = trimmed.toLowerCase() === current.toLowerCase();
  const formatOk = isUsernameFormatValid(trimmed);

  useEffect(() => {
    if (!trimmed || isOwn || !formatOk) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      checker(trimmed, controller.signal)
        .then((availability) =>
          setResult({
            value: trimmed,
            check: availability.available
              ? { status: "available" }
              : {
                  status: "unavailable",
                  message: usernameProblemMessage(availability.reason) ?? USERNAME_HINT,
                },
          }),
        )
        .catch(() => {
          if (!controller.signal.aborted) setResult({ value: trimmed, check: { status: "error" } });
        });
    }, DEBOUNCE_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [trimmed, isOwn, formatOk, checker]);

  if (!trimmed) return { status: "idle" };
  if (isOwn) return { status: "available" };
  if (!formatOk) return { status: "unavailable", message: USERNAME_HINT };
  return result?.value === trimmed ? result.check : { status: "checking" };
}
