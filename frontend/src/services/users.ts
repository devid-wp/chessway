import { apiFetch } from "@/services/api-client";
import type { User, UsernameAvailability, UserUpdate } from "@/types/api";

export function updateProfile(update: UserUpdate): Promise<User> {
  return apiFetch<User>("/users/me", { method: "PATCH", json: update });
}

export function checkUsername(username: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ username });
  return apiFetch<UsernameAvailability>(`/users/username-availability?${query}`, { signal });
}
