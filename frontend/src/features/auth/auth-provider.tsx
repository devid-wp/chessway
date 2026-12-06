"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { setCsrfToken } from "@/services/api-client";
import { getSession, logout } from "@/services/auth";
import type { User } from "@/types/api";

export type AuthState =
  | { status: "loading" }
  | { status: "authenticated"; user: User }
  | { status: "unauthenticated" }
  /** The API could not be reached; the session state is unknown. */
  | { status: "error" };

interface AuthContextValue {
  state: AuthState;
  /** Re-read the session from the API. */
  refresh: () => Promise<void>;
  /** Replace the cached user after a successful profile update. */
  setUser: (user: User) => void;
  signOut: (options?: { everywhere?: boolean }) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

async function loadSession(signal?: AbortSignal): Promise<AuthState> {
  try {
    const session = await getSession(signal);
    setCsrfToken(session?.csrf_token ?? null);
    return session
      ? { status: "authenticated", user: session.user }
      : { status: "unauthenticated" };
  } catch {
    return { status: "error" };
  }
}

/**
 * Client-side view of the backend session. The FastAPI backend is the source of
 * truth: this only mirrors `/api/v1/auth/me` and never trusts local state.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    loadSession(controller.signal).then((next) => {
      if (!controller.signal.aborted) setState(next);
    });
    return () => controller.abort();
  }, []);

  const refresh = useCallback(async () => {
    setState(await loadSession());
  }, []);

  const setUser = useCallback((user: User) => {
    setState({ status: "authenticated", user });
  }, []);

  const signOut = useCallback(async (options?: { everywhere?: boolean }) => {
    try {
      await logout(options);
    } finally {
      // Whatever the server said, drop local auth state; a stale CSRF token is
      // the only realistic failure and a fresh /auth/me resolves it.
      setCsrfToken(null);
      setState(await loadSession());
    }
  }, []);

  const value = useMemo(
    () => ({ state, refresh, setUser, signOut }),
    [state, refresh, setUser, signOut],
  );
  return <AuthContext value={value}>{children}</AuthContext>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside <AuthProvider>");
  return context;
}

/** The signed-in user. Only call beneath <AuthGuard>, which guarantees one. */
export function useCurrentUser(): User {
  const { state } = useAuth();
  if (state.status !== "authenticated") {
    throw new Error("useCurrentUser requires an authenticated session");
  }
  return state.user;
}
