"use client";

import { ArrowRight, ExternalLink, Loader2, Search } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Panel } from "@/components/page/panel";
import { UserAvatar } from "@/components/shell/user-avatar";
import { Button } from "@/components/ui/button";
import { TextField } from "@/features/auth/components/text-field";
import { connectAccount, lookupProfile } from "@/services/chesscom";
import type { ChessComConnection, ChessComProfile } from "@/types/api";

import { chesscomMessage, formatGameDate } from "../lib/format";
import { ChessComDisclaimer } from "./chesscom-disclaimer";

const USERNAME = /^[A-Za-z0-9_-]{3,25}$/;

const STEPS = [
  "Enter your Chess.com username. Only public data is used; no password.",
  "Chessway imports your whole public game history, month by month.",
  "Open any game to review it move by move and run Stockfish analysis.",
] as const;

/** First-run panel: find the public Chess.com profile, confirm it, start the import. */
export function ConnectChessCom({ onConnected }: { onConnected: (c: ChessComConnection) => void }) {
  const [username, setUsername] = useState("");
  const [profile, setProfile] = useState<ChessComProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"lookup" | "connect" | null>(null);

  async function lookup(event: FormEvent) {
    event.preventDefault();
    const name = username.trim();
    if (!USERNAME.test(name)) {
      setError(chesscomMessage("chesscom_invalid_username"));
      return;
    }
    setBusy("lookup");
    setError(null);
    try {
      setProfile(await lookupProfile(name));
    } catch (failure) {
      setError(chesscomMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  async function connect() {
    if (!profile) return;
    setBusy("connect");
    setError(null);
    try {
      onConnected(await connectAccount(profile.username));
    } catch (failure) {
      setError(chesscomMessage(failure));
      setBusy(null);
    }
  }

  return (
    <Panel
      aria-labelledby="connect-title"
      className="grid gap-0 md:grid-cols-[minmax(0,1fr)_320px]"
    >
      <div className="flex flex-col gap-5 p-5 sm:p-6">
        <div className="flex flex-col gap-1.5">
          <h2 id="connect-title" className="text-base font-semibold">
            Import your Chess.com games
          </h2>
          <p className="max-w-lg text-[13px] leading-relaxed text-muted-foreground">
            Connect your Chess.com username once. Chessway finds your public games, keeps them in
            your account and lets you review each one with engine analysis.
          </p>
        </div>

        {profile === null ? (
          <form onSubmit={lookup} className="flex max-w-md flex-col gap-3" noValidate>
            <TextField
              label="Chess.com username"
              name="chesscom-username"
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              maxLength={25}
              value={username}
              placeholder="e.g. your_username"
              error={error}
              onChange={(event) => {
                setUsername(event.target.value);
                if (error) setError(null);
              }}
            />
            <Button
              type="submit"
              className="self-start"
              disabled={!username.trim() || busy !== null}
            >
              {busy === "lookup" ? (
                <Loader2 aria-hidden className="animate-spin" />
              ) : (
                <Search aria-hidden />
              )}
              Find profile
            </Button>
          </form>
        ) : (
          <div className="flex max-w-md flex-col gap-4">
            <div className="flex items-center gap-3 rounded-md border bg-background/40 p-3">
              <UserAvatar
                name={profile.display_name ?? profile.username}
                src={profile.avatar_url}
                className="size-12 text-sm"
              />
              <div className="min-w-0 flex-1">
                <p className="flex items-center gap-2 truncate text-sm font-medium">
                  {profile.title && (
                    <span className="rounded-[3px] bg-primary/20 px-1 font-mono text-[10px] text-win">
                      {profile.title}
                    </span>
                  )}
                  <span className="truncate">{profile.display_name ?? profile.username}</span>
                </p>
                <p className="truncate font-mono text-xs text-muted-foreground">
                  {profile.username}
                  {profile.joined_at && ` · joined ${formatGameDate(profile.joined_at)}`}
                </p>
              </div>
              {profile.profile_url && (
                <a
                  href={profile.profile_url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="text-subtle-foreground hover:text-foreground"
                  aria-label="Open profile on Chess.com"
                >
                  <ExternalLink aria-hidden className="size-4" />
                </a>
              )}
            </div>
            {error && (
              <p role="alert" className="text-xs text-loss">
                {error}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button type="button" onClick={connect} disabled={busy !== null}>
                {busy === "connect" ? (
                  <Loader2 aria-hidden className="animate-spin" />
                ) : (
                  <ArrowRight aria-hidden />
                )}
                This is me — import games
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy !== null}
                onClick={() => {
                  setProfile(null);
                  setError(null);
                }}
              >
                Use another username
              </Button>
            </div>
          </div>
        )}
        <ChessComDisclaimer className="max-w-lg" />
      </div>

      <ol className="flex flex-col gap-4 border-t p-5 sm:p-6 md:border-t-0 md:border-l">
        {STEPS.map((step, index) => (
          <li key={step} className="flex gap-3">
            <span className="grid size-6 shrink-0 place-items-center rounded-[4px] bg-surface-raised font-mono text-[11px] text-muted-foreground ring-1 ring-border ring-inset">
              {index + 1}
            </span>
            <p className="text-xs leading-relaxed text-muted-foreground">{step}</p>
          </li>
        ))}
      </ol>
    </Panel>
  );
}
