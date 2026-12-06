"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { AuthStatusScreen } from "@/features/auth/components/auth-status-screen";

/**
 * Renders the application only for signed-in, onboarded users. `src/proxy.ts`
 * already redirects visitors without a session cookie; this is the
 * authoritative check against the API (expired or revoked sessions).
 */
export function AuthGuard({ children }: { children: ReactNode }) {
  const { state, refresh } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  const needsLogin = state.status === "unauthenticated";
  const needsOnboarding = state.status === "authenticated" && !state.user.onboarded;

  useEffect(() => {
    if (needsLogin) {
      const next = `${pathname}${window.location.search}`;
      router.replace(`/login?next=${encodeURIComponent(next)}`);
    } else if (needsOnboarding) {
      router.replace("/onboarding");
    }
  }, [needsLogin, needsOnboarding, pathname, router]);

  if (state.status === "error") {
    return <AuthStatusScreen variant="error" onRetry={refresh} />;
  }
  if (state.status !== "authenticated" || needsOnboarding) {
    return <AuthStatusScreen variant="loading" />;
  }
  return children;
}
