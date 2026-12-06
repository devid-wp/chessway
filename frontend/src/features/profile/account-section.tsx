"use client";

import { LogOut } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useAuth, useCurrentUser } from "@/features/auth/auth-provider";
import { FormNotice } from "@/features/auth/components/form-notice";
import { authErrorMessage } from "@/features/auth/lib/auth-errors";
import { googleSignInUrl } from "@/services/auth";

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

/** Linked sign-in methods and session controls. Reads `?linked` / `?error`. */
export function AccountSection() {
  const user = useCurrentUser();
  const { signOut } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [pending, setPending] = useState<"current" | "everywhere" | null>(null);

  const error = authErrorMessage(params.get("error"));
  const linked = params.get("linked") === "google";

  async function handleSignOut(everywhere: boolean) {
    setPending(everywhere ? "everywhere" : "current");
    try {
      await signOut({ everywhere });
    } finally {
      router.replace("/login");
    }
  }

  return (
    <div className="flex flex-col gap-5">
      {error && <FormNotice tone="error">{error}</FormNotice>}
      {linked && <FormNotice tone="success">Google account linked.</FormNotice>}
      {user.identities.some((identity) => identity.provider === "password") && (
        <p className="text-xs text-muted-foreground">
          To change your password, use{" "}
          <a href="/forgot-password" className="font-medium text-win hover:text-foreground">
            password reset
          </a>
          . It signs you out on every device.
        </p>
      )}

      <div className="flex flex-col gap-2">
        <p className="text-xs text-muted-foreground">Sign-in methods</p>
        <ul className="divide-y rounded-md border bg-background/40">
          {user.identities.map((identity) => (
            <li
              key={`${identity.provider}-${identity.created_at}`}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3"
            >
              <div className="min-w-0">
                <p className="text-[13px] font-medium">
                  {identity.provider === "password" ? "Email & password" : "Google"}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {identity.email ?? "No email shared"}
                </p>
              </div>
              <p className="font-mono text-[11px] text-subtle-foreground">
                Linked {dateFormat.format(new Date(identity.created_at))}
              </p>
            </li>
          ))}
        </ul>
        <a
          href={googleSignInUrl({ intent: "link", next: "/settings" })}
          className="self-start rounded text-xs font-medium text-win transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        >
          {user.identities.some((identity) => identity.provider === "google")
            ? "Link another Google account"
            : "Link a Google account"}
        </a>
      </div>

      <div className="flex flex-col gap-2 border-t pt-4">
        <p className="text-xs text-muted-foreground">Sessions</p>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            disabled={pending !== null}
            onClick={() => handleSignOut(false)}
          >
            <LogOut aria-hidden />
            {pending === "current" ? "Signing out…" : "Sign out"}
          </Button>
          <Button
            variant="destructive"
            disabled={pending !== null}
            onClick={() => handleSignOut(true)}
          >
            {pending === "everywhere" ? "Signing out…" : "Sign out on all devices"}
          </Button>
        </div>
      </div>
    </div>
  );
}
