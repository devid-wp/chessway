"use client";

import { useEffect, useState } from "react";

import { getAuthProviders } from "@/services/auth";
import type { AuthProviders } from "@/types/api";

export type ProvidersState =
  { status: "loading" } | { status: "ready"; providers: AuthProviders } | { status: "offline" };

/** Which sign-in methods the API has configured. */
export function useAuthProviders(): ProvidersState {
  const [state, setState] = useState<ProvidersState>({ status: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    getAuthProviders(controller.signal)
      .then((providers) => setState({ status: "ready", providers }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ status: "offline" });
      });
    return () => controller.abort();
  }, []);
  return state;
}
