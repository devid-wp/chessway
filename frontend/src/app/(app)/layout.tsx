import { Suspense } from "react";

import { AppShell } from "@/components/shell/app-shell";
import { AuthGuard } from "@/features/auth/components/auth-guard";

export default function AppLayout({ children }: LayoutProps<"/">) {
  // AuthGuard reads the pathname, which is only known at request time on
  // dynamic routes such as /games/[id]; Suspense lets the rest prerender.
  return (
    <Suspense>
      <AuthGuard>
        <AppShell>{children}</AppShell>
      </AuthGuard>
    </Suspense>
  );
}
