"use client";

import { RotateCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useBackendHealth, type BackendHealthState } from "@/hooks/use-backend-health";
import { cn } from "@/lib/utils";

type Tone = "pending" | "up" | "down";

function describe(state: BackendHealthState): { tone: Tone; label: string; detail: string } {
  switch (state.status) {
    case "loading":
      return { tone: "pending", label: "Checking…", detail: "Contacting the Chessway API" };
    case "offline":
      return { tone: "down", label: "Offline", detail: "The API could not be reached" };
    case "online": {
      const { data } = state;
      const healthy = data.status === "ok";
      return {
        tone: healthy ? "up" : "down",
        label: healthy ? "Operational" : "Degraded",
        detail: `API v${data.version} · ${data.environment} · database ${data.database}`,
      };
    }
  }
}

const dotTone: Record<Tone, string> = {
  pending: "bg-muted-foreground/50 animate-pulse",
  up: "bg-win",
  down: "bg-destructive",
};

export function BackendStatus() {
  const { state, refresh } = useBackendHealth();
  const { tone, label, detail } = describe(state);

  return (
    <div className="flex items-center justify-between gap-4 rounded-md border bg-background/40 px-4 py-3">
      <div className="flex min-w-0 items-center gap-3">
        <span aria-hidden className={cn("size-2 shrink-0 rounded-full", dotTone[tone])} />
        <div className="min-w-0">
          <p className="text-sm font-medium" role="status">
            System status: {label}
          </p>
          <p className="truncate text-xs text-muted-foreground">{detail}</p>
        </div>
      </div>
      <Button
        variant="ghost"
        size="icon-sm"
        onClick={refresh}
        disabled={state.status === "loading"}
        aria-label="Refresh system status"
      >
        <RotateCw />
      </Button>
    </div>
  );
}
