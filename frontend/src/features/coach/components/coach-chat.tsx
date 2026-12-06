"use client";

import { ArrowUp, History, Loader2, MessageSquarePlus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import type { GameRecord } from "@/features/chess/lib/types";
import { cn } from "@/lib/utils";
import type { CoachIntent, CoachMessage, MoveEval } from "@/types/api";

import { useCoach } from "../hooks/use-coach";
import { plyLabel } from "../lib/ply-label";
import { suggestionsFor } from "../lib/suggestions";
import { MessageContent } from "./message-content";
import type { BoardPreview } from "./variation-block";

/**
 * The conversation: stored history, suggested questions, the composer. Questions are sent
 * with the position currently on the board, and answered from the server's verified engine
 * context. Nothing is shown as coach output unless the server returned it.
 */
export function CoachChat({
  gameId,
  record,
  ply,
  move,
  hasEngine,
  previewFen,
  onGoToPly,
  onPreview,
}: {
  gameId: string;
  record: GameRecord;
  ply: number;
  /** Engine verdict on the move that led to the position on the board. */
  move: MoveEval | null;
  hasEngine: boolean;
  previewFen: string | null;
  onGoToPly: (ply: number) => void;
  onPreview: (preview: BoardPreview) => void;
}) {
  const coach = useCoach(gameId);
  const [draft, setDraft] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const limit = coach.status?.max_message_chars ?? 1500;
  const configured = coach.status?.configured !== false;
  const busy = coach.pending !== null;

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [coach.messages.length, coach.pending]);

  const send = async (content: string, intent?: CoachIntent) => {
    const text = content.trim();
    if (!text || busy || !configured) return;
    if (await coach.ask(text, ply, intent)) setDraft("");
  };

  const label = plyLabel(record.moves, ply);
  const suggestions = suggestionsFor(move);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between gap-2 border-b px-5 py-2.5">
        <details className="group relative">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-muted-foreground outline-none hover:bg-surface-raised hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
            <History aria-hidden className="size-4" />
            History
            <span className="font-mono text-xs tabular">({coach.sessions.length})</span>
          </summary>
          <div className="absolute left-0 z-20 mt-1 w-72 max-w-[calc(100vw-3rem)] rounded-lg border bg-surface p-1.5 shadow-lg">
            {coach.sessions.length === 0 ? (
              <p className="px-2.5 py-2 text-sm text-muted-foreground">No conversations yet.</p>
            ) : (
              <ul className="flex max-h-64 flex-col overflow-y-auto">
                {coach.sessions.map((session) => (
                  <li key={session.id} className="group/item flex items-center gap-1">
                    <button
                      type="button"
                      onClick={(event) => {
                        void coach.select(session.id);
                        event.currentTarget.closest("details")?.removeAttribute("open");
                      }}
                      aria-current={session.id === coach.activeId ? "true" : undefined}
                      className={cn(
                        "min-w-0 flex-1 rounded-md px-2.5 py-2 text-left hover:bg-surface-raised",
                        session.id === coach.activeId && "bg-surface-raised",
                      )}
                    >
                      <span className="block truncate text-sm">{session.title}</span>
                      <span className="text-xs text-subtle-foreground">
                        {new Date(session.updated_at).toLocaleDateString()} ·{" "}
                        {Math.ceil(session.message_count / 2)}{" "}
                        {session.message_count === 2 ? "question" : "questions"}
                      </span>
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete conversation ${session.title}`}
                      onClick={() => void coach.remove(session.id)}
                      className="rounded-md p-2 text-subtle-foreground hover:bg-surface-raised hover:text-loss focus-visible:outline-2 focus-visible:outline-ring"
                    >
                      <Trash2 aria-hidden className="size-4" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </details>
        <Button variant="ghost" size="sm" onClick={coach.startNew} disabled={busy}>
          <MessageSquarePlus aria-hidden />
          New
        </Button>
      </div>

      <div
        role="log"
        aria-label="Conversation with the coach"
        aria-live="polite"
        className="flex min-h-48 flex-1 flex-col gap-5 overflow-y-auto px-5 py-5 lg:max-h-[min(520px,calc(100dvh-420px))]"
      >
        {coach.loading ? (
          <p role="status" className="text-sm text-muted-foreground">
            Loading your conversations…
          </p>
        ) : coach.messages.length === 0 && !coach.pending ? (
          <p className="text-sm leading-relaxed text-muted-foreground">
            Ask about the position on the board. The coach explains what Stockfish found
            {hasEngine ? "" : " once this game is analysed"}, and says so when it can&rsquo;t be
            sure.
          </p>
        ) : null}

        {coach.messages.map((message) => (
          <Message
            key={message.id}
            message={message}
            record={record}
            previewFen={previewFen}
            onGoToPly={onGoToPly}
            onPreview={onPreview}
          />
        ))}

        {coach.pending && (
          <>
            <UserBubble
              content={coach.pending.content}
              ply={coach.pending.ply}
              record={record}
              onGoToPly={onGoToPly}
            />
            <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 aria-hidden className="size-4 animate-spin" />
              The coach is thinking…
            </p>
          </>
        )}
        <div ref={endRef} />
      </div>

      <div className="flex flex-col gap-3 border-t p-4">
        {coach.status && !coach.status.configured && (
          <p
            role="status"
            className="rounded-lg bg-surface-raised px-3 py-2.5 text-sm text-muted-foreground"
          >
            The AI coach isn&rsquo;t set up on this server (no OpenRouter API key), so questions
            can&rsquo;t be answered yet. Your games and Stockfish analysis work as usual.
          </p>
        )}
        {coach.error && (
          <p role="alert" className="text-sm text-loss">
            {coach.error}{" "}
            <span className="text-muted-foreground">Your question is still in the box.</span>
          </p>
        )}
        {configured && (
          <ul aria-label="Suggested questions" className="flex flex-wrap gap-1.5">
            {suggestions.map((suggestion) => (
              <li key={suggestion.question}>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void send(suggestion.question, suggestion.intent)}
                  className="rounded-full border bg-background px-3 py-1.5 text-left text-[13px] text-muted-foreground transition-colors hover:border-border-strong hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50"
                >
                  {suggestion.question}
                </button>
              </li>
            ))}
          </ul>
        )}
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void send(draft);
          }}
          className="flex items-end gap-2 rounded-lg border bg-background p-2"
        >
          <label htmlFor="coach-message" className="sr-only">
            Ask your coach
          </label>
          <textarea
            id="coach-message"
            rows={1}
            value={draft}
            maxLength={limit}
            disabled={!configured}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void send(draft);
              }
            }}
            placeholder={
              label ? `Ask about ${label}…` : "Ask your coach about the starting position…"
            }
            className="field-sizing-content max-h-40 min-h-9 flex-1 resize-none bg-transparent px-2 py-2 text-sm outline-none placeholder:text-subtle-foreground disabled:cursor-not-allowed"
          />
          <Button
            type="submit"
            size="icon-lg"
            disabled={busy || !draft.trim() || !configured}
            aria-label="Send question"
          >
            {busy ? <Loader2 aria-hidden className="animate-spin" /> : <ArrowUp aria-hidden />}
          </Button>
        </form>
        <p className="text-xs text-subtle-foreground">
          Answers are written by an AI model from Stockfish&rsquo;s analysis and can contain
          mistakes. Variations are checked against the rules; evaluations come from the engine.
        </p>
      </div>
    </div>
  );
}

function UserBubble({
  content,
  ply,
  record,
  onGoToPly,
}: {
  content: string;
  ply: number | null;
  record: GameRecord;
  onGoToPly: (ply: number) => void;
}) {
  const label = ply === null ? null : plyLabel(record.moves, ply);
  return (
    <div className="flex flex-col items-end gap-1">
      <p className="max-w-[90%] rounded-2xl rounded-br-md bg-surface-raised px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap">
        {content}
      </p>
      {ply !== null && (
        <button
          type="button"
          onClick={() => onGoToPly(ply)}
          className="rounded font-mono text-xs text-subtle-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        >
          at {label ?? "start position"}
        </button>
      )}
    </div>
  );
}

function Message({
  message,
  record,
  previewFen,
  onGoToPly,
  onPreview,
}: {
  message: CoachMessage;
  record: GameRecord;
  previewFen: string | null;
  onGoToPly: (ply: number) => void;
  onPreview: (preview: BoardPreview) => void;
}) {
  if (message.role === "user") {
    return (
      <UserBubble
        content={message.content}
        ply={message.ply}
        record={record}
        onGoToPly={onGoToPly}
      />
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <MessageContent
        content={message.content}
        record={record}
        ply={Math.min(message.ply ?? 0, record.moves.length)}
        previewFen={previewFen}
        onGoToPly={onGoToPly}
        onPreview={onPreview}
      />
      <p className="text-xs text-subtle-foreground">
        {message.engine_depth !== null
          ? `Grounded in Stockfish analysis (depth ${message.engine_depth})`
          : "No engine analysis was available for this answer"}
      </p>
    </div>
  );
}
