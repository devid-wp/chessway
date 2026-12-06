"use client";

import { useId, type ComponentProps, type ReactNode } from "react";

import { fieldClass } from "@/features/settings/settings-section";
import { cn } from "@/lib/utils";

type InputProps = Omit<ComponentProps<"input">, "id" | "className">;

/** Labelled input with an inline error (or hint), wired up for screen readers. */
export function TextField({
  label,
  error,
  hint,
  trailing,
  inputClassName,
  "aria-describedby": describedBy,
  ...props
}: InputProps & {
  label: string;
  error?: string | null;
  hint?: ReactNode;
  /** Content overlaid at the right edge of the input (e.g. a toggle button). */
  trailing?: ReactNode;
  inputClassName?: string;
}) {
  const id = useId();
  const messageId = `${id}-message`;
  const message = error ?? hint;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          aria-invalid={error ? true : undefined}
          aria-describedby={
            [message ? messageId : null, describedBy].filter(Boolean).join(" ") || undefined
          }
          className={cn(fieldClass, "h-10 aria-invalid:border-loss/60", inputClassName)}
          {...props}
        />
        {trailing && <div className="absolute inset-y-0 right-1 flex items-center">{trailing}</div>}
      </div>
      {message && (
        <p
          id={messageId}
          className={cn(
            "text-[11px] leading-relaxed",
            error ? "text-loss" : "text-subtle-foreground",
          )}
        >
          {message}
        </p>
      )}
    </div>
  );
}
