"use client";

import Link from "next/link";

import { useBackendHealth } from "@/hooks/use-backend-health";
import { cn } from "@/lib/utils";

/** Live API health from `/api/v1/health`, shown compactly in the top bar. */
export function SystemStatusIndicator() {
  const { state } = useBackendHealth();

  const { tone, label } =
    state.status === "loading"
      ? { tone: "bg-subtle-foreground animate-pulse", label: "Checking" }
      : state.status === "offline"
        ? { tone: "bg-loss", label: "API offline" }
        : state.data.status === "ok"
          ? { tone: "bg-win", label: "API online" }
          : { tone: "bg-draw", label: "API degraded" };

  return (
    <Link
      href="/settings#system"
      title="System status"
      className="inline-flex h-8 items-center gap-2 rounded-md px-2.5 text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", tone)} />
      <span role="status">{label}</span>
    </Link>
  );
}
