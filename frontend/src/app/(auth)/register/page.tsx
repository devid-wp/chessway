import type { Metadata } from "next";
import { Suspense } from "react";

import { RegisterPanel } from "@/features/auth/components/register-panel";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    // Reads search params (next), so it renders at request time.
    <Suspense fallback={<div className="h-[36rem] animate-pulse rounded-lg border bg-surface" />}>
      <RegisterPanel />
    </Suspense>
  );
}
