import type { Metadata } from "next";
import { Suspense } from "react";

import { LoginPanel } from "@/features/auth/components/login-panel";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    // Reads search params (next, error), so it renders at request time.
    <Suspense fallback={<div className="h-72 animate-pulse rounded-lg border bg-surface" />}>
      <LoginPanel />
    </Suspense>
  );
}
