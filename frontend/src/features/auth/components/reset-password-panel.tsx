"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { AuthPanel, authLinkClass } from "@/features/auth/components/auth-panel";
import { FormNotice } from "@/features/auth/components/form-notice";
import { PasswordField } from "@/features/auth/components/password-field";
import { PasswordRequirements } from "@/features/auth/components/password-requirements";
import { useAuthProviders } from "@/features/auth/hooks/use-auth-providers";
import { apiErrorMessage } from "@/features/auth/lib/auth-errors";
import { useFragmentToken } from "@/features/auth/lib/fragment-token";
import {
  DEFAULT_PASSWORD_MIN_LENGTH,
  passwordChecks,
  passwordMeetsChecks,
} from "@/features/auth/lib/password";
import { ApiError } from "@/services/api-client";
import { checkResetToken, resetPassword } from "@/services/auth";

export function ResetPasswordPanel() {
  const token = useFragmentToken();
  if (token === undefined)
    return <div className="h-72 animate-pulse rounded-lg border bg-surface" />;
  if (token === null) {
    return <InvalidLink message="This page needs the link from your password reset email." />;
  }
  return <ResetForm token={token} />;
}

function InvalidLink({ title = "Link not valid", message }: { title?: string; message: string }) {
  return (
    <AuthPanel id="reset-title" eyebrow="Account recovery" title={title}>
      <FormNotice tone="error">{message}</FormNotice>
      <Link href="/forgot-password" className={buttonVariants({ size: "lg", className: "w-full" })}>
        Request a new link
      </Link>
      <p className="text-center text-sm text-muted-foreground">
        <Link href="/login" className={authLinkClass}>
          Back to sign in
        </Link>
      </p>
    </AuthPanel>
  );
}

type LinkState =
  | { status: "checking" }
  | { status: "valid" }
  | { status: "invalid"; code?: string; message: string };

function ResetForm({ token }: { token: string }) {
  const router = useRouter();
  const providers = useAuthProviders();
  const [link, setLink] = useState<LinkState>({ status: "checking" });
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [touched, setTouched] = useState({ password: false, confirm: false });
  const [serverError, setServerError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const inFlight = useRef(false);

  useEffect(() => {
    let active = true;
    checkResetToken(token)
      .then(() => active && setLink({ status: "valid" }))
      .catch((error: unknown) => {
        if (!active) return;
        setLink({
          status: "invalid",
          code: error instanceof ApiError ? error.code : undefined,
          message: apiErrorMessage(error),
        });
      });
    return () => {
      active = false;
    };
  }, [token]);

  const minLength =
    providers.status === "ready"
      ? providers.providers.password_min_length
      : DEFAULT_PASSWORD_MIN_LENGTH;
  const checks = passwordChecks(password, { minLength });
  const confirmError =
    touched.confirm && confirm !== password ? "Passwords don't match." : undefined;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTouched({ password: true, confirm: true });
    if (inFlight.current || !passwordMeetsChecks(checks) || confirm !== password) return;
    inFlight.current = true;
    setSubmitting(true);
    setServerError(null);
    setFormError(null);
    try {
      await resetPassword(token, password, confirm);
      router.replace("/login?reset=1");
      return;
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        const fields = error.fieldErrors;
        setServerError(fields.password?.join(" ") ?? fields.password_confirm?.[0] ?? null);
      } else if (error instanceof ApiError && error.code?.startsWith("token_")) {
        setLink({ status: "invalid", code: error.code, message: apiErrorMessage(error) });
      } else {
        setFormError(apiErrorMessage(error));
      }
    }
    setSubmitting(false);
    inFlight.current = false;
  }

  if (link.status === "checking") {
    return <div className="h-72 animate-pulse rounded-lg border bg-surface" />;
  }
  if (link.status === "invalid") {
    return (
      <InvalidLink
        title={
          link.code === "token_expired"
            ? "Link expired"
            : link.code === "token_used"
              ? "Link already used"
              : "Link not valid"
        }
        message={link.message}
      />
    );
  }

  return (
    <AuthPanel
      id="reset-title"
      eyebrow="Account recovery"
      title="Choose a new password"
      description="After the change you'll be signed out on every device. Sign in again with your new password."
    >
      {formError && <FormNotice tone="error">{formError}</FormNotice>}
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <PasswordField
            label="New password"
            name="new-password"
            autoComplete="new-password"
            required
            maxLength={512}
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
              setTouched((t) => ({ ...t, password: true }));
              setServerError(null);
            }}
            disabled={submitting}
            error={serverError}
            aria-describedby="reset-password-requirements"
          />
          <PasswordRequirements
            id="reset-password-requirements"
            checks={checks}
            touched={touched.password && password.length > 0}
          />
        </div>
        <PasswordField
          label="Confirm new password"
          name="confirm-password"
          autoComplete="new-password"
          required
          maxLength={512}
          value={confirm}
          onChange={(event) => setConfirm(event.target.value)}
          onBlur={() => setTouched((t) => ({ ...t, confirm: true }))}
          disabled={submitting}
          error={confirmError}
        />
        <Button
          type="submit"
          size="lg"
          className="mt-1 w-full"
          disabled={submitting}
          aria-busy={submitting || undefined}
        >
          {submitting ? "Saving…" : "Change password"}
        </Button>
      </form>
    </AuthPanel>
  );
}
