"use client";

import { Check, LoaderCircle, X } from "lucide-react";

import type { UsernameCheck } from "@/features/auth/hooks/use-username-check";
import { USERNAME_HINT } from "@/features/auth/lib/username";
import { fieldClass } from "@/features/settings/settings-section";
import { cn } from "@/lib/utils";

export function UsernameField({
  value,
  onChange,
  check,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  check: UsernameCheck;
  disabled?: boolean;
}) {
  const message =
    check.status === "unavailable"
      ? check.message
      : check.status === "error"
        ? "Couldn't check availability right now."
        : check.status === "available"
          ? "Available"
          : USERNAME_HINT;

  return (
    <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
      Username
      <span className="relative">
        <span
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-sm text-subtle-foreground"
        >
          @
        </span>
        <input
          name="username"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
          required
          minLength={3}
          maxLength={20}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          aria-invalid={check.status === "unavailable" || undefined}
          aria-describedby="username-status"
          className={cn(fieldClass, "pr-9 pl-7 aria-invalid:border-loss/60")}
        />
        <span aria-hidden className="absolute top-1/2 right-3 -translate-y-1/2">
          {check.status === "checking" && (
            <LoaderCircle className="size-4 animate-spin text-subtle-foreground" />
          )}
          {check.status === "available" && <Check className="size-4 text-win" />}
          {check.status === "unavailable" && <X className="size-4 text-loss" />}
        </span>
      </span>
      <span
        id="username-status"
        aria-live="polite"
        className={cn(
          "text-[11px]",
          check.status === "unavailable" ? "text-loss" : "text-subtle-foreground",
          check.status === "available" && "text-win",
        )}
      >
        {message}
      </span>
    </label>
  );
}
