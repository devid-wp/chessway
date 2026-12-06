import { useSyncExternalStore } from "react";

/**
 * Emailed links carry their token in the URL fragment (`#token=...`), which
 * browsers never send to servers or put in `Referer`. The token is read once per
 * page load and then removed from the address bar and history.
 */
const captured = new Map<string, string | null>();

export function parseFragmentToken(hash: string): string | null {
  const match = /(?:^#|&)token=([A-Za-z0-9_-]{16,256})(?:&|$)/.exec(hash);
  return match?.[1] ?? null;
}

function readToken(): string | null {
  const path = window.location.pathname;
  if (!captured.has(path)) {
    const token = parseFragmentToken(window.location.hash);
    captured.set(path, token);
    if (window.location.hash) {
      window.history.replaceState(window.history.state, "", path + window.location.search);
    }
  }
  return captured.get(path) ?? null;
}

const subscribe = () => () => {};

/** `undefined` while rendering on the server, then the token or `null`. */
export function useFragmentToken(): string | null | undefined {
  return useSyncExternalStore(subscribe, readToken, () => undefined);
}
