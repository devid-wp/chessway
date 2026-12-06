import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** Shared text-input styling; also reused by `fieldClass` consumers. */
export const inputClass =
  "w-full rounded-lg border border-border bg-background px-3 text-sm text-foreground transition-colors outline-none placeholder:text-subtle-foreground hover:border-border-strong focus-visible:border-muted-foreground disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-loss/60";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(inputClass, "h-10", className)} {...props} />;
}
