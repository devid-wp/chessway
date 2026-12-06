import { describe, expect, it } from "vitest";

import { ApiError } from "@/services/api-client";

import { apiErrorMessage, authErrorMessage } from "./auth-errors";
import { parseFragmentToken } from "./fragment-token";
import { initials } from "./initials";
import { DEFAULT_AFTER_LOGIN, safeNextPath } from "./next-path";
import { looksLikeEmail, passwordChecks, passwordMeetsChecks } from "./password";
import { isUsernameFormatValid, usernameProblemMessage } from "./username";

describe("safeNextPath", () => {
  it.each([
    ["/play", "/play"],
    ["/settings?tab=profile#account", "/settings?tab=profile#account"],
  ])("keeps same-origin path %s", (input, expected) => {
    expect(safeNextPath(input)).toBe(expected);
  });

  it.each([
    null,
    "",
    "dashboard",
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "/\tx",
    "/api/v1/auth/logout",
    "/login",
    "/register?next=/play",
    "/reset-password",
    `/${"a".repeat(600)}`,
  ])("falls back for unsafe value %j", (input) => {
    expect(safeNextPath(input)).toBe(DEFAULT_AFTER_LOGIN);
  });
});

describe("usernames", () => {
  it("matches the backend format", () => {
    expect(isUsernameFormatValid("Ada_L-1")).toBe(true);
    expect(isUsernameFormatValid("ab")).toBe(false);
    expect(isUsernameFormatValid("1abc")).toBe(false);
    expect(isUsernameFormatValid("a".repeat(21))).toBe(false);
    expect(isUsernameFormatValid("ädam")).toBe(false);
  });

  it("explains availability problems", () => {
    expect(usernameProblemMessage("taken")).toMatch(/taken/);
    expect(usernameProblemMessage(null)).toBeNull();
  });
});

describe("authErrorMessage", () => {
  it("maps known and unknown codes", () => {
    expect(authErrorMessage("access_denied")).toMatch(/cancelled/);
    expect(authErrorMessage("something_new")).toMatch(/failed/);
    expect(authErrorMessage(null)).toBeNull();
  });
});

describe("initials", () => {
  it.each([
    ["Ada Lovelace", "AL"],
    ["Ada", "AD"],
    ["  ", "?"],
  ])("%s → %s", (name, expected) => {
    expect(initials(name)).toBe(expected);
  });
});

describe("passwordChecks", () => {
  const check = (password: string, context: { username?: string; email?: string } = {}) =>
    passwordMeetsChecks(passwordChecks(password, { minLength: 10, ...context }));

  it("accepts long passphrases", () => {
    expect(check("correct horse battery")).toBe(true);
  });

  it("rejects short, oversized and personal passwords", () => {
    expect(check("short")).toBe(false);
    expect(check("x".repeat(129))).toBe(false);
    expect(check("magnus-plays-chess", { username: "Magnus" })).toBe(false);
    expect(check("hikaru-is-the-best", { email: "hikaru@example.com" })).toBe(false);
  });

  it("validates email shape loosely", () => {
    expect(looksLikeEmail(" ada@example.com ")).toBe(true);
    expect(looksLikeEmail("ada@example")).toBe(false);
    expect(looksLikeEmail("a b@example.com")).toBe(false);
  });
});

describe("parseFragmentToken", () => {
  it("reads the token from the fragment only", () => {
    const token = "A".repeat(43);
    expect(parseFragmentToken(`#token=${token}`)).toBe(token);
    expect(parseFragmentToken(`#x=1&token=${token}`)).toBe(token);
    expect(parseFragmentToken("#token=short")).toBeNull();
    expect(parseFragmentToken("#token=<script>")).toBeNull();
    expect(parseFragmentToken("")).toBeNull();
  });
});

describe("apiErrorMessage", () => {
  it("maps API failures to user-facing text", () => {
    const limited = new ApiError(429, { detail: "x", code: "rate_limited" });
    limited.retryAfter = 120;
    expect(apiErrorMessage(limited)).toMatch(/2 minutes/);
    expect(apiErrorMessage(new ApiError(401, { detail: "Invalid email or password." }))).toBe(
      "Invalid email or password.",
    );
    expect(apiErrorMessage(new TypeError("fetch failed"))).toMatch(/reach/);
  });

  it("extracts field errors from a 422", () => {
    const error = new ApiError(422, {
      detail: [{ loc: ["body", "password_confirm"], msg: "Value error, Passwords don't match" }],
    });
    expect(error.fieldErrors).toEqual({ password_confirm: ["Passwords don't match"] });
  });
});
