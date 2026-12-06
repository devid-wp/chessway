"use client";

import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { AuthPanel, authLinkClass } from "@/features/auth/components/auth-panel";
import { FormNotice } from "@/features/auth/components/form-notice";
import { TextField } from "@/features/auth/components/text-field";
import { apiErrorMessage } from "@/features/auth/lib/auth-errors";
import { looksLikeEmail } from "@/features/auth/lib/password";
import { requestPasswordReset } from "@/services/auth";

export function ForgotPasswordPanel() {
  const [email, setEmail] = useState("");
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);

  const emailError = touched && !looksLikeEmail(email) ? "Enter a valid email address." : null;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTouched(true);
    if (inFlight.current || !looksLikeEmail(email)) return;
    inFlight.current = true;
    setSubmitting(true);
    setError(null);
    try {
      await requestPasswordReset(email.trim());
      setSentTo(email.trim());
    } catch (caught) {
      setError(apiErrorMessage(caught));
    } finally {
      setSubmitting(false);
      inFlight.current = false;
    }
  }

  return (
    <AuthPanel
      id="forgot-title"
      eyebrow="Account recovery"
      title="Reset your password"
      description="Enter the email address you signed up with and we'll send you a link to choose a new password."
    >
      {sentTo ? (
        <FormNotice tone="success">
          If <span className="font-medium">{sentTo}</span> has a Chessway account, we&apos;ve sent
          it instructions. The link expires soon and works once. Don&apos;t see it? Check your spam
          folder.
        </FormNotice>
      ) : (
        <>
          {error && <FormNotice tone="error">{error}</FormNotice>}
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
              onBlur={() => setTouched(true)}
              disabled={submitting}
              error={emailError}
            />
            <Button
              type="submit"
              size="lg"
              className="w-full"
              disabled={submitting || !email.trim()}
              aria-busy={submitting || undefined}
            >
              {submitting ? "Sending…" : "Send reset link"}
            </Button>
          </form>
        </>
      )}
      <p className="text-center text-sm text-muted-foreground">
        Remembered it?{" "}
        <Link href="/login" className={authLinkClass}>
          Back to sign in
        </Link>
      </p>
    </AuthPanel>
  );
}
