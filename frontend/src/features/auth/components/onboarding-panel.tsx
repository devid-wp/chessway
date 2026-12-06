"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { Panel } from "@/components/page/panel";
import { UserAvatar } from "@/components/shell/user-avatar";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/features/auth/auth-provider";
import { AuthStatusScreen } from "@/features/auth/components/auth-status-screen";
import { FormNotice } from "@/features/auth/components/form-notice";
import { useUsernameCheck } from "@/features/auth/hooks/use-username-check";
import { UsernameField } from "@/features/profile/username-field";
import { fieldClass } from "@/features/settings/settings-section";
import { ApiError } from "@/services/api-client";
import { updateProfile } from "@/services/users";
import type { User } from "@/types/api";

/** Final registration step: confirm a username and display name. */
export function OnboardingPanel() {
  const { state, refresh } = useAuth();
  const router = useRouter();

  const unauthenticated = state.status === "unauthenticated";
  const done = state.status === "authenticated" && state.user.onboarded;
  useEffect(() => {
    if (unauthenticated) router.replace("/login?next=%2Fonboarding");
    else if (done) router.replace("/dashboard");
  }, [unauthenticated, done, router]);

  if (state.status === "error") return <AuthStatusScreen variant="error" onRetry={refresh} />;
  if (state.status !== "authenticated" || done) return <AuthStatusScreen variant="loading" />;
  return <OnboardingForm user={state.user} />;
}

function OnboardingForm({ user }: { user: User }) {
  const { setUser } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState(user.username);
  const [displayName, setDisplayName] = useState(user.display_name);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const check = useUsernameCheck(username, user.username);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (check.status !== "available") return;
    setSubmitting(true);
    setError(null);
    try {
      const updated = await updateProfile({
        username: username.trim(),
        display_name: displayName,
      });
      setUser(updated);
      router.replace("/dashboard");
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.status === 409
          ? "That username was just taken. Try another."
          : "Couldn't save your profile. Please try again.",
      );
      setSubmitting(false);
    }
  }

  return (
    <Panel aria-labelledby="onboarding-title" className="flex flex-col gap-6 p-6 sm:p-8">
      <div className="flex items-center gap-3">
        <UserAvatar
          name={displayName || user.display_name}
          src={user.avatar_url}
          className="size-11 text-sm"
        />
        <div className="min-w-0">
          <p className="font-mono text-[11px] tracking-[0.14em] text-subtle-foreground uppercase">
            Almost there
          </p>
          <h1 id="onboarding-title" className="text-xl font-semibold tracking-[-0.02em]">
            Choose your username
          </h1>
        </div>
      </div>
      <p className="-mt-2 text-sm leading-relaxed text-muted-foreground">
        Other players will see your username in games and on your profile. You can change it later
        in Settings.
      </p>

      {error && <FormNotice tone="error">{error}</FormNotice>}

      <form onSubmit={onSubmit} className="flex flex-col gap-4">
        <UsernameField
          value={username}
          onChange={setUsername}
          check={check}
          disabled={submitting}
        />
        <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
          Display name
          <input
            name="display_name"
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            disabled={submitting}
            required
            maxLength={50}
            autoComplete="name"
            className={fieldClass}
          />
        </label>
        <Button
          type="submit"
          size="lg"
          disabled={submitting || check.status !== "available" || !displayName.trim()}
          className="mt-2 w-full"
        >
          {submitting ? "Saving…" : "Continue to Chessway"}
        </Button>
      </form>
    </Panel>
  );
}
