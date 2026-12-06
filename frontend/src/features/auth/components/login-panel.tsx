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
import { TextField } from "@/features/auth/components/text-field";
import { useAuthProviders } from "@/features/auth/hooks/use-auth-providers";
import { apiErrorMessage, authErrorMessage } from "@/features/auth/lib/auth-errors";
import { safeNextPath } from "@/features/auth/lib/next-path";
import { looksLikeEmail } from "@/features/auth/lib/password";
import { ApiError } from "@/services/api-client";
import { googleSignInUrl, loginWithPassword } from "@/services/auth";

export function LoginPanel() {
  const { state, refresh } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNextPath(params.get("next"));
  const oauthError = authErrorMessage(params.get("error"));
  const justReset = params.get("reset") === "1";
  const providers = useAuthProviders();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [emailTouched, setEmailTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const inFlight = useRef(false);

  // Already signed in (another tab, or just now): continue.
  useEffect(() => {
    if (state.status === "authenticated") {
      router.replace(state.user.onboarded ? next : "/onboarding");
    }
  }, [state, next, router]);

  const emailError =
    emailTouched && email.trim() && !looksLikeEmail(email) ? "Enter a valid email address." : null;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setEmailTouched(true);
    if (inFlight.current || !looksLikeEmail(email) || !password) return;
    inFlight.current = true;
    setSubmitting(true);
    setProblem(null);
    try {
      await loginWithPassword(email.trim(), password);
      // Same session architecture as Google: reload /auth/me (user + CSRF token);
      // the effect above then navigates.
      await refresh();
    } catch (error) {
      if (error instanceof ApiError && error.code === "account_disabled") {
        setProblem(authErrorMessage("account_disabled") ?? "");
      } else {
        setProblem(apiErrorMessage(error, "Invalid email or password."));
      }
      setPassword("");
      setSubmitting(false);
      inFlight.current = false;
    }
  }

  const googleState =
    providers.status === "ready"
      ? providers.providers.google
        ? "available"
        : "unavailable"
      : providers.status;

  return (
    <AuthPanel
      id="login-title"
      eyebrow="Welcome back"
      title={`Sign in to ${siteConfig.name}`}
      description="Your profile, ratings and settings follow you to every device."
    >
      {oauthError && <FormNotice tone="error">{oauthError}</FormNotice>}
      {justReset && !problem && (
        <FormNotice tone="success">Password changed. Sign in with your new password.</FormNotice>
      )}
      {providers.status === "offline" && (
        <FormNotice tone="error">Can&apos;t reach the Chessway API right now.</FormNotice>
      )}
      {problem && <FormNotice tone="error">{problem}</FormNotice>}

      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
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
          onChange={(event) => setEmail(event.target.value)}
          onBlur={() => setEmailTouched(true)}
          disabled={submitting}
          error={emailError}
        />
        <div className="flex flex-col gap-1.5">
          <PasswordField
            name="password"
            autoComplete="current-password"
            required
            maxLength={512}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            disabled={submitting}
          />
          <Link href="/forgot-password" className={`${authLinkClass} self-end text-xs`}>
            Forgot password?
          </Link>
        </div>
        <Button
          type="submit"
          size="lg"
          className="w-full"
          disabled={submitting || !email.trim() || !password}
          aria-busy={submitting || undefined}
        >
          {submitting ? "Signing in…" : "Sign in"}
        </Button>
      </form>

      <AuthDivider />

      <div className="flex flex-col gap-3">
        <GoogleButton href={googleSignInUrl({ next })} disabled={googleState !== "available"} />
        {googleState === "unavailable" && (
          <p className="text-center text-xs text-subtle-foreground">
            Google sign-in isn&apos;t configured on this server.
          </p>
        )}
      </div>

      <p className="text-center text-sm text-muted-foreground">
        New to {siteConfig.name}?{" "}
        <Link
          href={next === "/dashboard" ? "/register" : `/register?next=${encodeURIComponent(next)}`}
          className={authLinkClass}
        >
          Create an account
        </Link>
      </p>
    </AuthPanel>
  );
}
