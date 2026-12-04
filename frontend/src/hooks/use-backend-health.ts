"use client";

import { useCallback, useEffect, useState } from "react";

import { getHealth } from "@/services/health";
import type { HealthResponse } from "@/types/api";

export type BackendHealthState =
  { status: "loading" } | { status: "online"; data: HealthResponse } | { status: "offline" };

async function load(signal?: AbortSignal): Promise<BackendHealthState> {
  try {
    return { status: "online", data: await getHealth(signal) };
  } catch {
    return { status: "offline" };
  }
}

export function useBackendHealth() {
  const [state, setState] = useState<BackendHealthState>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then((next) => {
      if (!controller.signal.aborted) setState(next);
    });
    return () => controller.abort();
  }, []);

  const refresh = useCallback(async () => {
    setState({ status: "loading" });
    setState(await load());
  }, []);

  return { state, refresh };
}
