"use client";

import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Loader2,
  RefreshCw,
  Unlink,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Panel } from "@/components/page/panel";
import { UserAvatar } from "@/components/shell/user-avatar";
import { Button } from "@/components/ui/button";
import { disconnectAccount, syncAccount } from "@/services/chesscom";
import type { ChessComConnection } from "@/types/api";

import { isImporting } from "../hooks/use-chesscom-connection";
import { chesscomMessage, timeAgo } from "../lib/format";
import { ChessComDisclaimer } from "./chesscom-disclaimer";

/** Seconds left on the server's sync cooldown, counting down locally. */
export function useCountdown(seconds: number | null): number {
  const [left, setLeft] = useState(seconds ?? 0);
  useEffect(() => {
    // Reset whenever the server reports a new value.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLeft(seconds ?? 0);
    if (!seconds) return;
    const timer = window.setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    return () => window.clearInterval(timer);
  }, [seconds]);
  return left;
}

function SyncStatus({ connection }: { connection: ChessComConnection }) {
  const { sync } = connection;
  if (isImporting(connection)) {
    const total = sync.archives_total;
    const done = Math.min(sync.archives_done, total);
    const percent = total ? Math.round((done / total) * 100) : 0;
    return (
      <div role="status" className="flex flex-col gap-2">
        <p className="flex items-center gap-2 text-xs text-foreground">
          <Loader2 aria-hidden className="size-3.5 animate-spin text-muted-foreground" />
          {total
            ? `Importing month ${Math.min(done + 1, total)} of ${total}`
            : "Looking up your game archives…"}
          {sync.games_added > 0 && (
            <span className="text-muted-foreground">
              · {sync.games_added} new game{sync.games_added === 1 ? "" : "s"}
            </span>
          )}
        </p>
        <div
          className="h-1.5 overflow-hidden rounded-full bg-surface-raised"
          role="progressbar"
          aria-label="Import progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
        >
          <div
            className="h-full rounded-full bg-primary transition-[width] duration-500"
            style={{ width: `${Math.max(percent, 4)}%` }}
          />
        </div>
      </div>
    );
  }
  if (sync.status === "failed" || sync.status === "interrupted") {
    const message =
      sync.status === "interrupted"
        ? "The last import was interrupted (the server restarted). Sync to resume where it stopped."
        : chesscomMessage(sync.error_code ?? "", sync.error ?? "The last import failed.");
    return (
      <p role="alert" className="flex items-start gap-2 text-xs text-loss">
        <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
        <span>
          {message}
          {sync.games_added > 0 && ` ${sync.games_added} new games were saved before it stopped.`}
        </span>
      </p>
    );
  }
  return (
    <p role="status" className="flex items-center gap-2 text-xs text-muted-foreground">
      <CheckCircle2 aria-hidden className="size-3.5 text-win" />
      {connection.last_synced_at ? (
        <span>
          Up to date · synced {timeAgo(connection.last_synced_at)}
          {sync.games_added > 0 && ` · ${sync.games_added} new`}
        </span>
      ) : (
        <span>Waiting for the first import</span>
      )}
    </p>
  );
}

export function ConnectionCard({
  connection,
  onChange,
}: {
  connection: ChessComConnection;
  onChange: (connection: ChessComConnection | null) => void;
}) {
  const [busy, setBusy] = useState<"sync" | "disconnect" | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cooldown = useCountdown(connection.sync_available_in);
  const importing = isImporting(connection);
  const resumable = connection.sync.status === "interrupted" || connection.sync.status === "failed";
  const name = connection.display_name ?? connection.username;

  async function sync() {
    setBusy("sync");
    setError(null);
    try {
      onChange(await syncAccount());
    } catch (failure) {
      setError(chesscomMessage(failure));
    } finally {
      setBusy(null);
    }
  }

  async function disconnect() {
    setBusy("disconnect");
    setError(null);
    try {
      await disconnectAccount();
      onChange(null);
    } catch (failure) {
      setError(chesscomMessage(failure));
      setBusy(null);
    }
  }

  return (
    <Panel aria-labelledby="chesscom-title" className="flex flex-col gap-4 p-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <UserAvatar name={name} src={connection.avatar_url} className="size-11 text-sm" />
          <div className="min-w-0">
            <p className="font-mono text-[10px] tracking-[0.12em] text-subtle-foreground uppercase">
              Chess.com account
            </p>
            <h2
              id="chesscom-title"
              className="flex items-center gap-2 truncate text-sm font-semibold"
            >
              {connection.title && (
                <span className="rounded-[3px] bg-surface-raised px-1 font-mono text-[10px] text-foreground">
                  {connection.title}
                </span>
              )}
              <span className="truncate">{name}</span>
              {connection.profile_url && (
                <a
                  href={connection.profile_url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="text-subtle-foreground hover:text-foreground"
                  aria-label={`Open ${connection.username} on Chess.com`}
                >
                  <ExternalLink aria-hidden className="size-3.5" />
                </a>
              )}
            </h2>
            <p className="truncate font-mono text-xs text-muted-foreground">
              {connection.username}
            </p>
          </div>
        </div>
        <dl className="flex gap-6 text-xs">
          <div>
            <dt className="text-subtle-foreground">Games</dt>
            <dd className="font-mono text-base font-medium tabular">
              {connection.games_imported.toLocaleString()}
            </dd>
          </div>
          <div>
            <dt className="text-subtle-foreground">Months</dt>
            <dd className="font-mono text-base font-medium tabular">{connection.archives_known}</dd>
          </div>
        </dl>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant={resumable ? "default" : "outline"}
            onClick={sync}
            disabled={importing || busy !== null || (cooldown > 0 && !resumable)}
            title={cooldown > 0 && !resumable ? `Available in ${cooldown}s` : undefined}
          >
            <RefreshCw aria-hidden className={busy === "sync" || importing ? "animate-spin" : ""} />
            {resumable ? "Resume import" : cooldown > 0 ? `Sync in ${cooldown}s` : "Sync now"}
          </Button>
          {!confirming && (
            <Button
              type="button"
              variant="ghost"
              onClick={() => setConfirming(true)}
              disabled={busy !== null}
            >
              <Unlink aria-hidden />
              Disconnect
            </Button>
          )}
        </div>
      </div>

      <SyncStatus connection={connection} />

      {confirming && (
        <div
          role="alertdialog"
          aria-labelledby="disconnect-title"
          className="flex flex-col gap-3 rounded-md border border-loss/40 bg-loss/5 p-3 sm:flex-row sm:items-center sm:justify-between"
        >
          <p id="disconnect-title" className="text-xs leading-relaxed">
            Disconnect <span className="font-mono">{connection.username}</span>? All{" "}
            {connection.games_imported.toLocaleString()} imported games and their analyses will be
            deleted from Chessway. Your Chess.com account is not affected.
          </p>
          <div className="flex shrink-0 gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={disconnect}
              disabled={busy !== null}
            >
              {busy === "disconnect" && <Loader2 aria-hidden className="animate-spin" />}
              Disconnect and delete
            </Button>
          </div>
        </div>
      )}
      {error && (
        <p role="alert" className="text-xs text-loss">
          {error}
        </p>
      )}
      <ChessComDisclaimer />
    </Panel>
  );
}
