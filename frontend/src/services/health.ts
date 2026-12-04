import { ApiError, apiFetch } from "@/services/api-client";
import type { HealthResponse } from "@/types/api";

/** Fetch backend health. A 503 still carries a valid (degraded) report. */
export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  try {
    return await apiFetch<HealthResponse>("/health", { signal, cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 503 && error.body) {
      return error.body as HealthResponse;
    }
    throw error;
  }
}
