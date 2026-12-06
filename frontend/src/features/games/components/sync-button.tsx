"use client";

import { Loader2, RefreshCw } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { syncAccount } from "@/services/chesscom";
import type { ChessComConnection } from "@/types/api";

import { isImporting } from "../hooks/use-chesscom-connection";
import { chesscomMessage } from "../lib/format";
import { useCountdown } from "./connection-card";

/** Starts a Chess.com sync (the server enforces the cooldown; we mirror it). */
export function SyncButton({
  connection,
  onChange,
}: {
  connection: ChessComConnection;
  onChange: (connection: ChessComConnection) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cooldown = useCountdown(connection.sync_available_in);
  const importing = isImporting(connection);

  async function sync() {
    setBusy(true);
    setError(null);
    try {
      onChange(await syncAccount());
    } catch (failure) {
      setError(chesscomMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  const label = importing
    ? "Importing…"
    : cooldown > 0
      ? `Sync again in ${cooldown}s`
      : "Sync recent games";

  return (
    <div className="flex flex-col items-start gap-1.5 md:items-end">
      <Button size="lg" onClick={() => void sync()} disabled={busy || importing || cooldown > 0}>
        {busy || importing ? (
          <Loader2 aria-hidden className="animate-spin" />
        ) : (
          <RefreshCw aria-hidden />
        )}
        {label}
      </Button>
      {error && (
        <p role="alert" className="text-xs text-loss">
          {error}
        </p>
      )}
    </div>
  );
}
