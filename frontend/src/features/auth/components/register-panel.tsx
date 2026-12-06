"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { siteConfig } from "@/config/site";
import { useAuth } from "@/features/auth/auth-provider";
import { AuthDivider, AuthPanel, authLinkClass } from "@/features/auth/components/auth-panel";
import { FormNotice } from "@/features/auth/components/form-notice";
import { GoogleButton } from "@/features/auth/components/google-button";
import { PasswordField } from "@/features/auth/components/password-field";
import { PasswordRequirements } from "@/features/auth/components/password-requirements";
import { TextField } from "@/features/auth/components/text-field";
import { useAuthProviders } from "@/features/auth/hooks/use-auth-providers";
import { useUsernameCheck } from "@/features/auth/hooks/use-username-check";
import { apiErrorMessage } from "@/features/auth/lib/auth-errors";
import { safeNextPath } from "@/features/auth/lib/next-path";
import {
  DEFAULT_PASSWORD_MIN_LENGTH,
  looksLikeEmail,
  passwordChecks,
  passwordMeetsChecks,
} from "@/features/auth/lib/password";
import { UsernameField } from "@/features/profile/username-field";
import { ApiError } from "@/services/api-client";
import { checkUsernamePublic, googleSignInUrl, registerWithPassword } from "@/services/auth";

const FORM_FIELDS = ["email", "username", "password", "password_confirm"] as const;
type FieldErrors = Partial<Record<(typeof FORM_FIELDS)[number], string>>;

export function RegisterPanel() {
  const { state, refresh } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNextPath(params.get("next"));
  const providers = useAuthProviders();

  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [touched, setTouched] = useState({ email: false, password: false, confirm: false });
  const [serverErrors, setServerErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const inFlight = useRef(false);
  const usernameCheck = useUsernameCheck(username, "", checkUsernamePublic);

  useEffect(() => {
    if (state.status === "authenticated") router.replace(next);
  }, [state, next, router]);

  const minLength =
    providers.status === "ready"
      ? providers.providers.password_min_length
      : DEFAULT_PASSWORD_MIN_LENGTH;
  const googleAvailable = providers.status === "ready" && providers.providers.google;
  const checks = passwordChecks(password, { minLength, username, email });

  const errors: FieldErrors = {
    email:
      serverErrors.email ??
      (touched.email && !looksLikeEmail(email) ? "Enter a valid email address." : undefined),
    password: serverErrors.password,
    password_confirm:
      serverErrors.password_confirm ??
      (touched.confirm && confirm !== password ? "Passwords don't match." : undefined),
  };

  function clearServerError(field: keyof FieldErrors) {
    if (serverErrors[field]) setServerErrors((current) => ({ ...current, [field]: undefined }));
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTouched({ email: true, password: true, confirm: true });
    const valid =
      usernameCheck.status === "available" &&
      looksLikeEmail(email) &&
      passwordMeetsChecks(checks) &&
      confirm === password;
    if (inFlight.current || !valid) return;

    inFlight.current = true;
    setSubmitting(true);
    setFormError(null);
    setServerErrors({});
    try {
      await registerWithPassword({
        email: email.trim(),
        username: username.trim(),
        password,
        password_confirm: confirm,
      });
      // Signed in already. Reload /auth/me (user + CSRF token); the effect above
      // then sends the user to `next`, which defaults to /dashboard.
      await refresh();
      return;
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        const fields = error.fieldErrors;
        setServerErrors({
          email: fields.email?.[0],
          username: fields.username?.[0],
          password: fields.password?.join(" "),
          password_confirm: fields.password_confirm?.[0],
        });
        if (!FORM_FIELDS.some((field) => fields[field])) {
          setFormError("Please check the form and try again.");
        }
      } else if (error instanceof ApiError && error.code === "username_taken") {
        setServerErrors({ username: "This username was just taken. Try another." });
      } else if (error instanceof ApiError && error.code === "email_taken") {
        setServerErrors({ email: "An account with this email already exists. Try signing in." });
      } else {
        setFormError(apiErrorMessage(error));
      }
    }
    setSubmitting(false);
    inFlight.current = false;
  }

  const usernameDisplayCheck = serverErrors.username
    ? ({ status: "unavailable", message: serverErrors.username } as const)
    : usernameCheck;

  return (
    <AuthPanel
      id="register-title"
      eyebrow="Join"
      title={`Create your ${siteConfig.name} account`}
      description="Play, review your games and track your progress across every time control."
    >
      {providers.status === "offline" && (
        <FormNotice tone="error">Can&apos;t reach the Chessway API right now.</FormNotice>
      )}
      {formError && <FormNotice tone="error">{formError}</FormNotice>}

      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        <UsernameField
          value={username}
          onChange={(value) => {
            setUsername(value);
            clearServerError("username");
          }}
          check={usernameDisplayCheck}
          disabled={submitting}
        />
        <TextField
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          autoCapitalize="none"
          spellCheck={false}
          required
          maxLength={320}
          value={email}
          onChange={(event) => {
            setEmail(event.target.value);
            clearServerError("email");
          }}
          onBlur={() => setTouched((t) => ({ ...t, email: true }))}
          disabled={submitting}
          error={errors.email}
        />
        <div className="flex flex-col gap-2">
          <PasswordField
            name="new-password"
            autoComplete="new-password"
            required
            maxLength={512}
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
              setTouched((t) => ({ ...t, password: true }));
              clearServerError("password");
            }}
            disabled={submitting}
            error={errors.password}
            aria-describedby="password-requirements"
          />
          <PasswordRequirements
            id="password-requirements"
            checks={checks}
            touched={touched.password && password.length > 0}
          />
        </div>
        <PasswordField
          label="Confirm password"
          name="confirm-password"
          autoComplete="new-password"
          required
          maxLength={512}
          value={confirm}
          onChange={(event) => {
            setConfirm(event.target.value);
            clearServerError("password_confirm");
          }}
          onBlur={() => setTouched((t) => ({ ...t, confirm: true }))}
          disabled={submitting}
          error={errors.password_confirm}
        />
        <Button
          type="submit"
          size="lg"
          className="mt-1 w-full"
          disabled={submitting}
          aria-busy={submitting || undefined}
        >
          {submitting ? "Creating account…" : "Create account"}
        </Button>
      </form>

      <AuthDivider />

      <GoogleButton
        href={googleSignInUrl({ next })}
        label="Sign up with Google"
        disabled={!googleAvailable}
      />

      <p className="text-center text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href="/login" className={authLinkClass}>
          Sign in
        </Link>
      </p>
    </AuthPanel>
  );
}
