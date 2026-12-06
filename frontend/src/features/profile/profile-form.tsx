"use client";

import { useState, type FormEvent } from "react";

import { UserAvatar } from "@/components/shell/user-avatar";
import { Button } from "@/components/ui/button";
import { useAuth, useCurrentUser } from "@/features/auth/auth-provider";
import { FormNotice } from "@/features/auth/components/form-notice";
import { useUsernameCheck } from "@/features/auth/hooks/use-username-check";
import { UsernameField } from "@/features/profile/username-field";
import { fieldClass } from "@/features/settings/settings-section";
import { ApiError } from "@/services/api-client";
import { updateProfile } from "@/services/users";
import type { UserUpdate } from "@/types/api";

type Feedback = { tone: "success" | "error"; text: string } | null;

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return "That username is already taken.";
    if (error.status === 422) return "Some values are not valid. Check the fields and try again.";
    if (error.status === 401 || error.status === 403) {
      return "Your session changed. Reload the page and try again.";
    }
  }
  return "Couldn't save your profile. Please try again.";
}

export function ProfileForm() {
  const user = useCurrentUser();
  const { setUser } = useAuth();
  const [username, setUsername] = useState(user.username);
  const [displayName, setDisplayName] = useState(user.display_name);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const check = useUsernameCheck(username, user.username);

  const changes: UserUpdate = {};
  if (username.trim() !== user.username) changes.username = username.trim();
  if (displayName.trim() !== user.display_name) changes.display_name = displayName;
  const dirty = Object.keys(changes).length > 0;
  const canSave = dirty && !saving && check.status === "available" && displayName.trim() !== "";
  const hasProviderPicture = user.identities.length > 0;

  async function save(update: UserUpdate, successText: string) {
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await updateProfile(update);
      setUser(updated);
      setUsername(updated.username);
      setDisplayName(updated.display_name);
      setFeedback({ tone: "success", text: successText });
    } catch (error) {
      setFeedback({ tone: "error", text: errorText(error) });
    } finally {
      setSaving(false);
    }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (canSave) void save(changes, "Profile saved.");
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-4">
        <UserAvatar name={user.display_name} src={user.avatar_url} className="size-14 text-base" />
        <div className="flex flex-col gap-1.5">
          <p className="text-xs text-muted-foreground">
            {user.avatar_url
              ? "Your picture comes from your Google account."
              : "Showing your initials."}
          </p>
          {user.avatar_url ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={saving}
              onClick={() => void save({ avatar: "none" }, "Picture removed.")}
              className="self-start"
            >
              Use initials instead
            </Button>
          ) : (
            hasProviderPicture && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={saving}
                onClick={() => void save({ avatar: "provider" }, "Google picture restored.")}
                className="self-start"
              >
                Use Google picture
              </Button>
            )
          )}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
          Display name
          <input
            name="display_name"
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            disabled={saving}
            required
            maxLength={50}
            autoComplete="name"
            className={fieldClass}
          />
        </label>
        <UsernameField value={username} onChange={setUsername} check={check} disabled={saving} />
      </div>

      {feedback && <FormNotice tone={feedback.tone}>{feedback.text}</FormNotice>}

      <div className="flex items-center gap-2">
        <Button type="submit" disabled={!canSave}>
          {saving ? "Saving…" : "Save changes"}
        </Button>
        {dirty && !saving && (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setUsername(user.username);
              setDisplayName(user.display_name);
              setFeedback(null);
            }}
          >
            Discard
          </Button>
        )}
      </div>
    </form>
  );
}
